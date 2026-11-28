"use strict";

(() => {

    // ====================================================
    // 1. WORKSPACE CONFIGURATION AND STATE
    // ====================================================

    const BASE_URL = "/dashboard/workflow";

    const byId = (id) => document.getElementById(id);

    const elements = {
        select: byId("wf-claim-select"),
        load: byId("wf-load-baselines"),
        refresh: byId("wf-refresh"),
        message: byId("wf-message"),
        content: byId("wf-content"),
        title: byId("wf-claim-title"),
        status: byId("wf-claim-status"),
        summary: byId("wf-summary"),
        lines: byId("wf-lines"),
        findings: byId("wf-findings"),
        security: byId("wf-security"),
        corrections: byId("wf-corrections"),
        reviews: byId("wf-review-controls"),
        decisions: byId("wf-decision-controls"),
        csrf: byId("wf-csrf-token"),
    };

    const state = {
        claims: [],
        packet: null,
        busy: false,
        sessionExpired: false,
        assessment: null,
    };


    // ====================================================
    // 2. SAFE DOM RENDERING
    // ====================================================

    // Never insert document content using innerHTML.

    function node(tag, value, className) {

        const element = document.createElement(tag);

        if (value !== undefined && value !== null) {
            element.textContent = String(value);
        }

        if (className) {
            element.className = className;
        }

        return element;
    }

    function readable(value) {

        if (value === null ||
            value === undefined ||
            value === "") {

            return "Not provided";
        }

        // Preserve original evidence values exactly.
        // Never alter filenames, identifiers, explanations
        // or security references for visual presentation.
        return String(value);
    }

    function money(value) {

        // The synthetic programme workbook uses USD.
        // Do not apply this formatter to international
        // AI receipt extraction results.

        if (
            value === null ||
            value === undefined ||
            value === ""
        ) {
            return "Not provided";
        }

        const amount = Number(value);

        if (!Number.isFinite(amount)) {
            return "Not verified";
        }

        return new Intl.NumberFormat("en-US", {
            style: "currency",
            currency: "USD",
        }).format(amount);
    }

    function message(text, kind = "info") {

        elements.message.textContent = text;

        elements.message.dataset.kind = kind;
    }

    function addField(parent, label, value) {

        const paragraph = node("p");

        paragraph.append(
            node("strong", label + ": "),
            document.createTextNode(readable(value))
        );

        parent.append(paragraph);
    }

    function addCard(label, value) {

        const card = node("div", null, "wf-card");

        card.append(
            node("span", label, "muted"),
            node("strong", value)
        );

        elements.summary.append(card);
    }


    // ====================================================
    // 3. AUTHENTICATED BROWSER REQUESTS
    // ====================================================

    async function request(path, options = {}) {

        const method = options.method || "GET";

        const headers = {
            "Accept": "application/json",
        };

        // API credentials are never sent by JavaScript.
        // Browser mutations require the session CSRF token.

        if (method === "POST") {

            headers["X-CSRF-Token"] =
                elements.csrf.value;

            if (options.body !== undefined) {
                headers["Content-Type"] =
                    "application/json";
            }
        }

        const response = await fetch(
            BASE_URL + path,
            {
                method,
                headers,
                credentials: "same-origin",
                cache: "no-store",
                redirect: "error",
                body: options.body === undefined
                    ? undefined
                    : JSON.stringify(options.body),
            }
        );

        if (response.status === 401) {

            state.sessionExpired = true;

            throw new Error(
                "Session expired. Sign in again."
            );
        }

        if (response.status === 403) {

            throw new Error(
                "Access denied. Refresh the page or sign in again."
            );
        }

        if (response.status === 409) {

            throw new Error(
                "Workflow conflict. Refresh the claim and request a new assessment."
            );
        }

        if (!response.ok) {

            throw new Error(
                `Request unsuccessful (HTTP ${response.status}).`
            );
        }

        return response.json();
    }


    // ====================================================
    // 4. REQUEST AND DUPLICATE SUBMISSION PROTECTION
    // ====================================================

    function updateControls() {

        const locked =
            state.busy || state.sessionExpired;

        elements.select.disabled =
            locked || state.claims.length === 0;

        elements.load.disabled =
            locked || state.claims.length === 0;

        elements.refresh.disabled =
            locked || !elements.select.value;

        // Prevent repeated preview or submission clicks
        // while an authenticated request is in progress.

        for (const button of document.querySelectorAll(
            "#workflow-panel [data-workflow-action]"
        )) {

            button.disabled = locked;
        }

    }

    function clearAssessment() {

        state.assessment = null;

        elements.reviews.replaceChildren();

        elements.decisions.replaceChildren();
    }

    function clearPacket() {

        state.packet = null;

        clearAssessment();

        elements.content.hidden = true;

        elements.summary.replaceChildren();

        elements.lines.replaceChildren();

        elements.findings.replaceChildren();

        elements.security.replaceChildren();

        elements.corrections.replaceChildren();
    }

    async function runTask(task) {

        if (state.busy || state.sessionExpired) {
            return;
        }

        state.busy = true;

        updateControls();

        try {

            await task();

        } catch (error) {

            clearPacket();

            message(
                error instanceof Error
                    ? error.message
                    : "Unable to complete the request.",
                "error"
            );

        } finally {

            state.busy = false;

            updateControls();
        }
    }


    // ====================================================
    // 5. TRUSTED CLAIM SELECTION
    // ====================================================

    async function loadClaims() {

        const result = await request("/claims");

        if (!Array.isArray(result.claims)) {

            throw new Error(
                "Invalid claim selection response."
            );
        }

        state.claims = result.claims;

        elements.select.replaceChildren();

        for (const claim of state.claims) {

            const option = node(
                "option",
                `${claim.claim_id} — ${claim.participant_id}`
            );

            option.value = claim.claim_id;

            elements.select.append(option);
        }

        if (state.claims.length === 0) {

            message("No claims are available.");

            return;
        }

        await loadPacket();
    }


    // ====================================================
    // 6. EXPENSE LINE PRESENTATION
    // ====================================================

    function linePresentation(line, baselineReady) {

        // Financial results are unavailable until the
        // server confirms that the baseline is initialised.
        if (baselineReady !== true) {

            return [
                "Validation required",
                "Validation required",
                "Not verified",
                "Not verified",
            ];
        }

        // Accept only non-negative integer finding counts.
        // Never convert absent or malformed counts to zero.
        function verifiedCount(value) {

            return Number.isSafeInteger(value) && value >= 0
                ? value
                : "Not verified";
        }

        function verifiedResult(value) {

            return typeof value === "string" && value.trim()
                ? value
                : "Not verified";
        }

        return [
            verifiedResult(line.original_result),
            verifiedResult(line.current_result),
            verifiedCount(line.resolved_finding_count),
            verifiedCount(line.unresolved_finding_count),
        ];
    }

    function renderLines(lines, baselineReady) {

        elements.lines.replaceChildren();

        for (const line of lines) {

            const row = node("tr");

            const values = [
                line.line_id,
                line.category,
                money(line.claimed),
                money(line.receipt_total),
                line.expense_date,
                line.receipt_date,
                line.document_file,
                ...linePresentation(line, baselineReady),
            ];

            for (const value of values) {

                row.append(
                    node("td", readable(value))
                );
            }

            elements.lines.append(row);
        }
    }


    // ====================================================
    // 7. PERSISTED FINANCIAL FINDINGS
    // ====================================================

    function renderFindings(packet) {

        elements.findings.replaceChildren();

        if (!packet.baseline_ready) {

            elements.findings.append(
                node(
                    "p",
                    "Initialise verified baselines before assessing financial findings.",
                    "muted"
                )
            );

            return;
        }

        if (packet.findings.length === 0) {

            elements.findings.append(
                node(
                    "p",
                    "No persisted financial findings. A human decision is still required."
                )
            );

            return;
        }

        for (const finding of packet.findings) {

            const card = node(
                "div", null, "wf-finding"
            );

            card.dataset.state =
                finding.state || "unknown";

            card.append(
                node(
                    "h4",
                    `${finding.rule_id} — ${readable(finding.error_type)}`
                )
            );

            const status = node(
                "span",
                readable(finding.state),
                "wf-status"
            );

            status.dataset.state =
                finding.state || "unknown";

            card.append(status);

            addField(card, "Line", finding.line_id);

            addField(
                card,
                "Explanation",
                finding.explanation
            );

            addField(card, "Owner", finding.owner);

            addField(
                card,
                "Document",
                finding.document_file
            );

            addField(
                card,
                "Additional human review",
                finding.needs_human_review === true
                    ? "Required"
                    : finding.needs_human_review === false
                        ? "No additional flag"
                        : "Not verified"
            );

            elements.findings.append(card);
        }
    }


    // ====================================================
    // 8. SECURITY OBSERVATIONS
    // ====================================================

    function renderSecurity(packet) {

        elements.security.replaceChildren();

        if (!packet.baseline_ready) {

            elements.security.append(
                node(
                    "p",
                    "Security baseline not yet confirmed.",
                    "muted"
                )
            );

            return;
        }

        if (packet.security_flags.length === 0) {

            elements.security.append(
                node(
                    "p",
                    "No persisted security observations."
                )
            );

            return;
        }

        for (const observation of packet.security_flags) {

            const card = node(
                "div", null, "wf-finding"
            );

            addField(
                card,
                "Security rule",
                observation.rule_id
            );

            addField(
                card,
                "Expense line",
                observation.line_id
            );

            addField(
                card,
                "Observation",
                observation.observation_type
            );

            addField(
                card,
                "Document",
                observation.document_file
            );

            addField(
                card,
                "Human review",
                observation.needs_human_review === true
                    ? "Required"
                    : "Check observation"
            );

            elements.security.append(card);
        }
    }


    // ====================================================
    // 9. CURRENT CLAIM PACKET
    // ====================================================


    // ====================================================
    // CORRECTION AND REPLACEMENT EVIDENCE HISTORY
    // ====================================================

    function evidenceLink(claimId, evidenceId) {

        // Accept only canonical UUID4 evidence identifiers.
        // Never construct a link from an uploaded filename.

        const uuid4 =
            /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

        if (
            typeof evidenceId !== "string" ||
            !uuid4.test(evidenceId)
        ) {

            return node(
                "p",
                "Evidence reference unavailable.",
                "muted"
            );
        }

        const link = node(
            "a",
            "Download replacement PDF"
        );

        // Use only the fixed same-origin browser endpoint.
        // Authentication is supplied by the session cookie.
        // The server independently verifies PDF integrity.

        link.href =
            BASE_URL +
            `/claims/${encodeURIComponent(claimId)}` +
            `/evidence/${encodeURIComponent(evidenceId)}`;

        link.setAttribute("download", "");

        return link;
    }


    // ====================================================
    // REPLACEMENT FINANCIAL RECHECK RESULTS
    // ====================================================

    function renderRecheck(parent, recheck) {

        parent.append(
            node("h4", "Replacement Financial Recheck")
        );

        if (!recheck || typeof recheck !== "object") {

            parent.append(
                node(
                    "p",
                    "No replacement financial recheck recorded.",
                    "muted"
                )
            );

            return;
        }

        const ruleNames = {
            R1: "Receipt availability",
            R2: "Amount consistency",
            R3: "Programme date eligibility",
        };

        const results = recheck.rule_results;

        for (const ruleId of ["R1", "R2", "R3"]) {

            const result = results?.[ruleId];

            let outcome = "Unconfirmed";

            // Only recognised rule outcomes are displayed
            // as verified results. Unknown values remain
            // unconfirmed.

            if (result === "pass") {
                outcome = "PASS";
            } else if (result === "fail") {
                outcome = "FAIL";
            } else if (
                result &&
                typeof result === "object"
            ) {

                if (result.status === "pass") {
                    outcome = "PASS";
                } else if (result.status === "fail") {
                    outcome = "FAIL";
                }
            }

            addField(
                parent,
                `${ruleId} — ${ruleNames[ruleId]}`,
                outcome
            );
        }

        addField(
            parent,
            "All financial rules passed",
            recheck.all_rules_passed === true
                ? "Yes"
                : recheck.all_rules_passed === false
                    ? "No"
                    : "Unconfirmed"
        );

        addField(
            parent,
            "Additional human review",
            recheck.needs_human_review === true
                ? "Required"
                : recheck.needs_human_review === false
                    ? "No additional flag"
                    : "Unconfirmed"
        );

        addField(
            parent,
            "Security observation",
            recheck.security_detected === true
                ? "Detected — human inspection required"
                : recheck.security_detected === false
                    ? "None detected by recheck"
                    : "Unconfirmed"
        );

        if (Array.isArray(recheck.review_reasons)) {

            for (const reason of recheck.review_reasons) {

                if (typeof reason === "string") {

                    addField(
                        parent,
                        "Review reason",
                        reason
                    );
                }
            }
        }

        parent.append(
            node(
                "p",
                "Advisory financial assessment only. " +
                "An authorised human reviewer must " +
                "make the workflow decision.",
                "muted"
            )
        );
    }


    // ====================================================
    // DISPLAY PERSISTED PARTICIPANT CORRECTIONS
    // ====================================================

    function renderCorrections(packet) {

        elements.corrections.replaceChildren();

        elements.corrections.append(
            node("h3", "Correction & Evidence History")
        );

        if (packet.corrections.length === 0) {

            elements.corrections.append(
                node(
                    "p",
                    "No participant corrections recorded.",
                    "muted"
                )
            );

            return;
        }

        // Display newest corrections first without
        // changing the original packet data.

        const corrections = [...packet.corrections].sort(
            (a, b) =>
                String(b.submitted_at || "").localeCompare(
                    String(a.submitted_at || "")
                )
        );

        for (const correction of corrections) {

            const card = node(
                "div", null, "wf-finding"
            );

            card.append(
                node(
                    "h4",
                    `${readable(correction.line_id)} — ` +
                    `${readable(correction.rule_id)}`
                )
            );

            addField(
                card,
                "Correction record",
                correction.correction_id
            );

            addField(
                card,
                "Submitted",
                correction.submitted_at
            );

            addField(
                card,
                "Submission state",
                correction.state
            );

            addField(
                card,
                "Participant explanation",
                correction.explanation
            );

            // Distinguish historical submission state
            // from the current persisted finding state.

            const currentFinding = packet.findings.find(
                finding =>
                    finding.line_id === correction.line_id &&
                    finding.rule_id === correction.rule_id
            );

            if (currentFinding) {

                addField(
                    card,
                    "Current finding state",
                    currentFinding.state
                );

                addField(
                    card,
                    "Active correction",
                    currentFinding.correction_id ===
                        correction.correction_id
                        ? "Yes"
                        : "Historical record"
                );
            }

            if (correction.evidence_id) {

                addField(
                    card,
                    "Replacement document",
                    correction.document_file
                );

                addField(
                    card,
                    "Evidence reference",
                    correction.evidence_id
                );

                addField(
                    card,
                    "Document SHA-256",
                    correction.document_sha256
                );

                card.append(
                    evidenceLink(
                        packet.claim_id,
                        correction.evidence_id
                    )
                );

            } else {

                card.append(
                    node(
                        "p",
                        "Explanation-only correction. " +
                        "No replacement PDF attached.",
                        "muted"
                    )
                );
            }

            renderRecheck(card, correction.recheck);

            elements.corrections.append(card);
        }
    }


    // ====================================================
    // PERSISTED FINAL HUMAN DECISION HISTORY
    // ====================================================

    function renderDecisionHistory(packet) {

        const section = node("div");

        section.append(
            node("h3", "Final Human Decision History")
        );

        if (packet.decisions.length === 0) {

            section.append(
                node(
                    "p",
                    "No final human decision recorded.",
                    "muted"
                )
            );

        } else {

            for (const decision of packet.decisions) {

                const card = node(
                    "div", null, "wf-finding"
                );

                const status = node(
                    "span",
                    readable(decision.outcome),
                    "wf-status"
                );

                status.dataset.state =
                    decision.outcome;

                card.append(status);

                addField(
                    card,
                    "Decision reference",
                    decision.decision_id
                );

                addField(
                    card,
                    "Authorised reviewer",
                    decision.reviewer_id
                );

                addField(
                    card,
                    "Decision date",
                    decision.decided_at
                );

                addField(
                    card,
                    "Human justification",
                    decision.justification
                );

                addField(
                    card,
                    "Finalised",
                    decision.finalised === true
                        ? "Yes"
                        : "Unconfirmed"
                );

                if (
                    Array.isArray(
                        decision.acknowledged_flags
                    )
                ) {

                    for (
                        const flag of
                        decision.acknowledged_flags
                    ) {

                        addField(
                            card,
                            "Acknowledged flag",
                            flag
                        );
                    }
                }

                section.append(card);
            }
        }

        elements.corrections.append(section);
    }


    // ====================================================
    // CURRENT CLAIM PACKET RENDERING
    // ====================================================


    // ====================================================
    // HUMAN FINDING REVIEW CONTROLS
    // ====================================================

    function workflowButton(label, handler) {

        const button = node(
            "button", label, "wf-button"
        );

        button.type = "button";

        button.dataset.workflowAction = "true";

        button.addEventListener(
            "click",
            () => runTask(handler)
        );

        return button;
    }


    // ====================================================
    // DETERMINE AVAILABLE HUMAN REVIEW ACTIONS
    // ====================================================

    function availableReviewActions(finding, packet) {

        if (
            packet.workflow_enabled !== true ||
            packet.finalised !== false
        ) {
            return [];
        }

        if (finding.state === "open") {

            return ["waive"];
        }

        if (finding.state === "correction_submitted") {

            const correction = packet.corrections.find(
                item =>
                    item.correction_id ===
                        finding.correction_id &&
                    item.line_id === finding.line_id &&
                    item.rule_id === finding.rule_id
            );

            const actions = ["waive", "return"];

            // This is a presentation-level safeguard.
            // The backend independently verifies the
            // replacement document and financial rules.

            if (
                correction?.evidence_id &&
                correction.recheck?.all_rules_passed === true &&
                correction.recheck?.requires_reviewer_decision === true &&
                correction.recheck?.advisory_only === true &&
                ["R1", "R2", "R3"].every(
                    rule =>
                        correction.recheck.rule_results?.[rule]
                        === "pass"
                )
            ) {

                actions.unshift("resolve");
            }

            return actions;
        }

        return [];
    }


    // ====================================================
    // RENDER AVAILABLE FINDING REVIEW CONTROLS
    // ====================================================

    function renderReviewControls(packet) {

        elements.reviews.replaceChildren();

        elements.reviews.append(
            node("h3", "Human Finding Review")
        );

        if (
            !packet.workflow_enabled ||
            packet.finalised
        ) {

            elements.reviews.append(
                node(
                    "p",
                    "Finding review is unavailable for this claim state.",
                    "muted"
                )
            );

            return;
        }

        let actionable = 0;

        const labels = {
            resolve: "Preview Resolution",
            waive: "Preview Waiver",
            return: "Preview Return for Correction",
        };

        for (const finding of packet.findings) {

            const actions = availableReviewActions(
                finding, packet
            );

            if (actions.length === 0) {
                continue;
            }

            actionable += 1;

            const card = node(
                "div", null, "wf-finding"
            );

            card.append(
                node(
                    "h4",
                    `${finding.line_id} — ${finding.rule_id}`
                )
            );

            addField(
                card,
                "Finding",
                finding.error_type
            );

            addField(
                card,
                "Current state",
                finding.state
            );

            const toolbar = node(
                "div", null, "wf-toolbar"
            );

            for (const action of actions) {

                toolbar.append(
                    workflowButton(
                        labels[action],
                        () => previewFindingReview(
                            packet,
                            finding,
                            action
                        )
                    )
                );
            }

            card.append(toolbar);

            elements.reviews.append(card);
        }

        if (actionable === 0) {

            elements.reviews.append(
                node(
                    "p",
                    "No findings currently require a workflow action.",
                    "muted"
                )
            );
        }
    }


    // ====================================================
    // REQUEST VERIFIED REVIEW ASSESSMENT
    // ====================================================

    async function previewFindingReview(
        packet,
        finding,
        action
    ) {

        // Never reuse an assessment from another claim
        // or a previous workflow operation.

        if (
            state.packet !== packet ||
            elements.select.value !== packet.claim_id ||
            !availableReviewActions(
                finding, packet
            ).includes(action)
        ) {

            throw new Error(
                "Claim state changed. Refresh the claim."
            );
        }

        clearAssessment();

        renderDecisionControls(packet);

        message("Requesting verified finding assessment...");

        const payload = {
            line_id: finding.line_id,
            rule_id: finding.rule_id,
            action,
        };

        const preview = await request(
            `/claims/${encodeURIComponent(packet.claim_id)}` +
            "/reviews/preview",
            {
                method: "POST",
                body: payload,
            }
        );

        const transitions = {
            resolve: "resolved",
            waive: "waived",
            return: "open",
        };

        // Validate the response before presenting it
        // as a confirmed assessment.

        if (
            preview.claim_id !== packet.claim_id ||
            preview.line_id !== finding.line_id ||
            preview.rule_id !== finding.rule_id ||
            preview.action !== action ||
            preview.state !== finding.state ||
            preview.proposed_state !== transitions[action] ||
            typeof preview.version !== "string" ||
            !/^[0-9a-f]{64}$/.test(preview.version) ||
            typeof preview.reviewer_id !== "string" ||
            !preview.reviewer_id.trim()
        ) {

            throw new Error(
                "Invalid finding assessment. Refresh the claim."
            );
        }

        const assessment = {
            kind: "finding_review",
            claimId: packet.claim_id,
            payload,
            version: preview.version,
        };

        state.assessment = assessment;

        renderReviewAssessment(
            packet,
            preview,
            assessment
        );

        message(
            "Verified assessment received. Inspect the evidence before confirming.",
            "success"
        );
    }


    // ====================================================
    // PRESENT REVIEW ASSESSMENT AND JUSTIFICATION
    // ====================================================

    function renderReviewAssessment(
        packet,
        preview,
        assessment
    ) {

        elements.reviews.replaceChildren();

        elements.reviews.append(
            node("h3", "Verified Human Review Assessment")
        );

        const card = node(
            "div", null, "wf-finding"
        );

        addField(card, "Claim", preview.claim_id);

        addField(card, "Expense line", preview.line_id);

        addField(card, "Financial rule", preview.rule_id);

        addField(card, "Reviewer", preview.reviewer_id);

        addField(card, "Selected action", preview.action);

        addField(card, "Current state", preview.state);

        addField(
            card,
            "Proposed state",
            preview.proposed_state
        );

        if (preview.finding) {

            addField(
                card,
                "Finding explanation",
                preview.finding.explanation
            );

            addField(
                card,
                "Responsible party",
                preview.finding.owner
            );

            addField(
                card,
                "Original human review flag",
                preview.finding.needs_human_review === true
                    ? "Required"
                    : "Check original finding"
            );
        }

        if (preview.correction) {

            addField(
                card,
                "Participant explanation",
                preview.correction.explanation
            );

            addField(
                card,
                "Correction reference",
                preview.correction_id
            );

            renderRecheck(
                card,
                preview.correction.recheck
            );
        }

        if (preview.evidence_id) {

            addField(
                card,
                "Replacement document",
                preview.evidence?.document_file
            );

            addField(
                card,
                "Evidence reference",
                preview.evidence_id
            );

            addField(
                card,
                "Document SHA-256",
                preview.document_sha256
            );

            card.append(
                evidenceLink(
                    packet.claim_id,
                    preview.evidence_id
                )
            );
        }

        addField(
            card,
            "Assessment version",
            preview.version
        );

        // Explain the consequences of the selected
        // human action without implying claim approval.

        const explanations = {
            resolve:
                "Resolution confirms that the finding " +
                "has been addressed by verified evidence.",
            waive:
                "Waiver records a human exception. " +
                "It does not establish that the original " +
                "financial discrepancy was corrected.",
            return:
                "Returning the finding reopens it for " +
                "participant correction.",
        };

        card.append(
            node(
                "p",
                explanations[preview.action]
            )
        );

        const field = node(
            "div", null, "wf-field"
        );

        const label = node(
            "label", "Human review justification"
        );

        label.htmlFor = "wf-review-justification";

        const justification = node("textarea");

        justification.id = "wf-review-justification";

        justification.rows = 4;

        justification.maxLength = 2000;

        justification.required = true;

        justification.placeholder =
            "Explain the reason for this review action.";

        field.append(label, justification);

        card.append(field);

        const confirmation = node("input");

        confirmation.type = "checkbox";

        confirmation.id = "wf-review-confirmation";

        const confirmationLabel = node(
            "label",
            " I have reviewed the assessment and supporting " +
            "evidence and accept responsibility for this action."
        );

        confirmationLabel.htmlFor =
            confirmation.id;

        const confirmationRow = node("p");

        confirmationRow.append(
            confirmation,
            confirmationLabel
        );

        card.append(confirmationRow);

        const toolbar = node(
            "div", null, "wf-toolbar"
        );

        const submit = workflowButton(
            "Confirm Human Review",
            async () => {

                const reason =
                    justification.value.trim();

                if (
                    !reason ||
                    reason.length > 2000 ||
                    !confirmation.checked
                ) {

                    message(
                        "Provide a justification and confirm your review.",
                        "error"
                    );

                    return;
                }

                await submitFindingReview(
                    assessment,
                    reason
                );
            }
        );

        const cancel = workflowButton(
            "Cancel Assessment",
            async () => {

                clearAssessment();

                // Restore both workflow control groups.
                renderReviewControls(packet);

                renderDecisionControls(packet);

                message("Review assessment cancelled.");
            }
        );

        toolbar.append(submit, cancel);

        card.append(toolbar);

        elements.reviews.append(card);
    }


    // ====================================================
    // SUBMIT VERSION-BOUND HUMAN REVIEW
    // ====================================================

    async function submitFindingReview(
        assessment,
        justification
    ) {

        if (
            state.assessment !== assessment ||
            assessment.kind !== "finding_review" ||
            state.packet?.claim_id !== assessment.claimId ||
            elements.select.value !== assessment.claimId ||
            state.packet.workflow_enabled !== true
        ) {

            throw new Error(
                "Assessment is no longer current. Refresh the claim."
            );
        }

        message("Submitting authorised human review...");

        const result = await request(
            `/claims/${encodeURIComponent(assessment.claimId)}` +
            "/reviews",
            {
                method: "POST",
                body: {
                    ...assessment.payload,
                    justification,
                    expected_version: assessment.version,
                },
            }
        );

        // The server is the authority on the actual
        // resulting state. Never update findings locally
        // based only on the selected action.

        const expectedStates = {
            resolve: "resolved",
            waive: "waived",
            return: "open",
        };

        if (
            result.claim_id !== assessment.claimId ||
            result.line_id !== assessment.payload.line_id ||
            result.rule_id !== assessment.payload.rule_id ||
            result.action !== assessment.payload.action ||
            result.new_state !==
                expectedStates[assessment.payload.action] ||
            result.assessment_version !== assessment.version ||
            typeof result.review_id !== "string" ||
            !result.review_id
        ) {

            throw new Error(
                "Review response could not be confirmed. " +
                "Refresh the claim before attempting another action."
            );
        }

        clearAssessment();

        await loadPacket();

        message(
            "Human review recorded successfully. " +
            `Current finding state: ${readable(result.new_state)}.`,
            "success"
        );
    }


    // ====================================================
    // CURRENT CLAIM PACKET RENDERING
    // ====================================================


    // ====================================================
    // FINAL HUMAN DECISION ELIGIBILITY
    // ====================================================

    function availableDecisionActions(packet) {

        if (
            packet.workflow_enabled !== true ||
            packet.finalised !== false ||
            !Array.isArray(packet.findings)
        ) {
            return [];
        }

        // Approval requires every financial finding
        // to be resolved. Waivers do not establish verified
        // financial evidence and cannot enable approval.
        // The server independently verifies eligibility.

        const approvalEligible = packet.findings.every(
            finding => finding.state === "resolved"
        );

        return approvalEligible
            ? ["approve", "reject"]
            : ["reject"];
    }


    // ====================================================
    // RENDER FINAL DECISION CONTROLS
    // ====================================================

    function renderDecisionControls(packet) {

        elements.decisions.replaceChildren();

        elements.decisions.append(
            node("h3", "Final Human Decision")
        );

        const actions = availableDecisionActions(packet);

        if (actions.length === 0) {

            elements.decisions.append(
                node(
                    "p",
                    "Final decision unavailable for this claim state.",
                    "muted"
                )
            );

            return;
        }

        elements.decisions.append(
            node(
                "p",
                "Only an authorised human reviewer may " +
                "approve or reject this claim."
            )
        );

        if (!actions.includes("approve")) {

            elements.decisions.append(
                node(
                    "p",
                    "Approval is unavailable while findings remain unresolved.",
                    "muted"
                )
            );
        }

        const toolbar = node(
            "div", null, "wf-toolbar"
        );

        for (const action of actions) {

            toolbar.append(
                workflowButton(
                    action === "approve"
                        ? "Preview Approval"
                        : "Preview Rejection",
                    () => previewFinalDecision(
                        packet, action
                    )
                )
            );
        }

        elements.decisions.append(toolbar);
    }


    // ====================================================
    // VALIDATE REQUIRED SECURITY ACKNOWLEDGEMENTS
    // ====================================================

    function validDecisionFlags(flags) {

        return (
            Array.isArray(flags) &&
            flags.every(
                flag =>
                    typeof flag === "string" &&
                    flag.trim().length > 0 &&
                    flag.length <= 512
            ) &&
            new Set(flags).size === flags.length
        );
    }


    // ====================================================
    // REQUEST VERSION-BOUND DECISION ASSESSMENT
    // ====================================================

    async function previewFinalDecision(packet, action) {

        if (
            state.packet !== packet ||
            elements.select.value !== packet.claim_id ||
            !availableDecisionActions(packet).includes(action)
        ) {

            throw new Error(
                "Claim state changed. Refresh the claim."
            );
        }

        clearAssessment();

        renderReviewControls(packet);

        renderDecisionControls(packet);

        message("Requesting verified final decision assessment...");

        const preview = await request(
            `/claims/${encodeURIComponent(packet.claim_id)}` +
            "/decisions/preview",
            {
                method: "POST",
                body: {action},
            }
        );

        if (
            preview.claim_id !== packet.claim_id ||
            preview.participant_id !== packet.participant_id ||
            preview.action !== action ||
            typeof preview.version !== "string" ||
            !/^[0-9a-f]{64}$/.test(preview.version) ||
            !validDecisionFlags(preview.required_flags) ||
            !preview.finding_states ||
            typeof preview.finding_states !== "object" ||
            Array.isArray(preview.finding_states)
        ) {

            throw new Error(
                "Invalid final decision assessment. Refresh the claim."
            );
        }

        if (
            state.packet !== packet ||
            elements.select.value !== packet.claim_id
        ) {

            throw new Error(
                "Claim selection changed during assessment."
            );
        }

        const assessment = {
            kind: "final_decision",
            claimId: packet.claim_id,
            action,
            version: preview.version,
            requiredFlags: [...preview.required_flags],
        };

        state.assessment = assessment;

        renderFinalDecisionAssessment(
            packet,
            preview,
            assessment
        );

        message(
            "Verified decision assessment received. Review all evidence and flags.",
            "success"
        );
    }


    // ====================================================
    // EXPLAIN SECURITY AND HUMAN REVIEW FLAGS
    // ====================================================

    function describeDecisionFlag(flag) {

        const descriptions = {
            "original-human-review":
                "Original finding requires human review",
            "original-security":
                "Original document security observation",
            "replacement-human-review":
                "Replacement evidence requires human review",
            "replacement-security":
                "Replacement document security observation",
            "historical-human-review":
                "Historical correction requires human review",
            "historical-security":
                "Historical correction security observation",
        };

        const separator = flag.indexOf(":");

        const category = separator >= 0
            ? flag.slice(0, separator)
            : flag;

        return descriptions[category] ||
            "Additional mandatory reviewer acknowledgement";
    }


    // ====================================================
    // RENDER VERIFIED FINAL DECISION ASSESSMENT
    // ====================================================

    function renderFinalDecisionAssessment(
        packet,
        preview,
        assessment
    ) {

        elements.decisions.replaceChildren();

        elements.decisions.append(
            node("h3", "Verified Final Decision Assessment")
        );

        const card = node(
            "div", null, "wf-finding"
        );

        addField(card, "Claim", preview.claim_id);

        addField(
            card,
            "Participant",
            preview.participant_id
        );

        addField(
            card,
            "Proposed human decision",
            preview.action
        );

        addField(
            card,
            "Assessment version",
            preview.version
        );

        // Display the verified persisted finding states.

        card.append(
            node("h4", "Verified Finding States")
        );

        const findings = Object.entries(
            preview.finding_states
        );

        if (findings.length === 0) {

            card.append(
                node(
                    "p",
                    "No financial findings recorded.",
                    "muted"
                )
            );
        }

        for (const [findingId, findingState] of findings) {

            addField(card, findingId, findingState);
        }

        // Display verified replacement evidence references.

        card.append(
            node("h4", "Verified Resolution Evidence")
        );

        const resolutions = Object.entries(
            preview.resolutions || {}
        );

        if (resolutions.length === 0) {

            card.append(
                node(
                    "p",
                    "No verified resolution evidence included in this assessment.",
                    "muted"
                )
            );
        }

        for (const [findingId, resolution] of resolutions) {

            const evidenceCard = node(
                "div", null, "wf-finding"
            );

            addField(
                evidenceCard,
                "Finding reference",
                findingId
            );

            addField(
                evidenceCard,
                "Reviewer",
                resolution.reviewer_id
            );

            addField(
                evidenceCard,
                "Review reference",
                resolution.review_id
            );

            addField(
                evidenceCard,
                "Evidence reference",
                resolution.evidence_id
            );

            addField(
                evidenceCard,
                "Document SHA-256",
                resolution.document_sha256
            );

            if (resolution.evidence_id) {

                evidenceCard.append(
                    evidenceLink(
                        packet.claim_id,
                        resolution.evidence_id
                    )
                );
            }

            card.append(evidenceCard);
        }

        // Display original security observations.

        card.append(
            node("h4", "Security Observations")
        );

        const observations = Object.entries(
            preview.security_observations || {}
        );

        if (observations.length === 0) {

            card.append(
                node(
                    "p",
                    "No original security observations recorded.",
                    "muted"
                )
            );
        }

        for (const [observationId, observation] of observations) {

            addField(
                card,
                "Observation reference",
                observationId
            );

            addField(
                card,
                "Observation type",
                observation.observation_type
            );

            addField(
                card,
                "Supporting document",
                observation.document_file
            );
        }

        // Every server-required flag receives its own
        // unchecked acknowledgement control.

        card.append(
            node("h4", "Mandatory Acknowledgements")
        );

        const flagControls = [];

        if (assessment.requiredFlags.length === 0) {

            card.append(
                node(
                    "p",
                    "No additional mandatory flags returned by the server.",
                    "muted"
                )
            );
        }

        assessment.requiredFlags.forEach(
            (flag, index) => {

                const row = node("div", null, "wf-field");

                const checkbox = node("input");

                checkbox.type = "checkbox";

                checkbox.id = `wf-decision-flag-${index}`;

                const label = node(
                    "label",
                    " " + describeDecisionFlag(flag)
                );

                label.htmlFor = checkbox.id;

                row.append(checkbox, label);

                addField(row, "Flag reference", flag);

                flagControls.push({flag, checkbox});

                card.append(row);
            }
        );

        // Require a non-empty human justification.

        const field = node(
            "div", null, "wf-field"
        );

        const label = node(
            "label", "Final human decision justification"
        );

        label.htmlFor = "wf-decision-justification";

        const justification = node("textarea");

        justification.id = "wf-decision-justification";

        justification.rows = 4;

        justification.maxLength = 2000;

        justification.required = true;

        justification.placeholder =
            "Explain the reason for your final decision.";

        field.append(label, justification);

        card.append(field);

        // Explicit finality confirmation.

        const confirmation = node("input");

        confirmation.type = "checkbox";

        confirmation.id = "wf-final-confirmation";

        const confirmationLabel = node(
            "label",
            " I have reviewed the evidence and understand " +
            "that this is a final human decision."
        );

        confirmationLabel.htmlFor = confirmation.id;

        const confirmationRow = node("p");

        confirmationRow.append(
            confirmation,
            confirmationLabel
        );

        card.append(confirmationRow);

        const toolbar = node(
            "div", null, "wf-toolbar"
        );

        toolbar.append(
            workflowButton(
                assessment.action === "approve"
                    ? "Confirm Final Approval"
                    : "Confirm Final Rejection",
                async () => {

                    const reason = justification.value.trim();

                    const acknowledgedFlags = flagControls
                        .filter(item => item.checkbox.checked)
                        .map(item => item.flag);

                    if (
                        !reason ||
                        reason.length > 2000 ||
                        !confirmation.checked ||
                        acknowledgedFlags.length !==
                            assessment.requiredFlags.length
                    ) {

                        message(
                            "Provide a justification, acknowledge every " +
                            "required flag and confirm the final decision.",
                            "error"
                        );

                        return;
                    }

                    await submitFinalDecision(
                        assessment,
                        reason,
                        acknowledgedFlags
                    );
                }
            )
        );

        toolbar.append(
            workflowButton(
                "Cancel Decision Assessment",
                async () => {

                    clearAssessment();

                    // Restore both workflow control groups.
                    renderReviewControls(packet);

                    renderDecisionControls(packet);

                    message("Final decision assessment cancelled.");
                }
            )
        );

        card.append(toolbar);

        elements.decisions.append(card);
    }


    // ====================================================
    // VERIFY EXACT ACKNOWLEDGEMENT SET
    // ====================================================

    function exactDecisionFlags(required, supplied) {

        if (
            !validDecisionFlags(required) ||
            !validDecisionFlags(supplied) ||
            required.length !== supplied.length
        ) {
            return false;
        }

        const suppliedSet = new Set(supplied);

        return required.every(
            flag => suppliedSet.has(flag)
        );
    }


    // ====================================================
    // SUBMIT FINAL VERSION-BOUND HUMAN DECISION
    // ====================================================

    async function submitFinalDecision(
        assessment,
        justification,
        acknowledgedFlags
    ) {

        if (
            state.assessment !== assessment ||
            assessment.kind !== "final_decision" ||
            state.packet?.claim_id !== assessment.claimId ||
            elements.select.value !== assessment.claimId ||
            !availableDecisionActions(state.packet)
                .includes(assessment.action) ||
            !exactDecisionFlags(
                assessment.requiredFlags,
                acknowledgedFlags
            ) ||
            typeof justification !== "string" ||
            !justification.trim() ||
            justification.length > 2000
        ) {

            throw new Error(
                "Decision assessment is no longer valid. Refresh the claim."
            );
        }

        message("Submitting final authorised human decision...");

        const result = await request(
            `/claims/${encodeURIComponent(assessment.claimId)}` +
            "/decisions",
            {
                method: "POST",
                body: {
                    action: assessment.action,
                    justification,
                    expected_version: assessment.version,
                    acknowledged_flags: acknowledgedFlags,
                },
            }
        );

        const expectedOutcome =
            assessment.action === "approve"
                ? "approved"
                : "rejected";

        // Never infer successful finalisation from the
        // selected action alone.

        if (
            result.claim_id !== assessment.claimId ||
            result.action !== assessment.action ||
            result.outcome !== expectedOutcome ||
            result.assessment_version !== assessment.version ||
            result.human_decision !== true ||
            result.finalised !== true ||
            typeof result.decision_id !== "string" ||
            !result.decision_id ||
            !exactDecisionFlags(
                assessment.requiredFlags,
                result.acknowledged_flags
            )
        ) {

            clearAssessment();

            throw new Error(
                "Decision response could not be confirmed. " +
                "Refresh the claim before attempting another action."
            );
        }

        clearAssessment();

        // Remove stale operational controls immediately.
        // Reload the persisted claim instead of fabricating
        // a local finalised state.

        elements.reviews.replaceChildren();

        elements.decisions.replaceChildren();

        await loadPacket();

        message(
            `Final human decision recorded: ${expectedOutcome}.`,
            "success"
        );
    }


    // ====================================================
    // CURRENT CLAIM PACKET RENDERING
    // ====================================================

    function renderPacket(packet) {

        clearAssessment();

        elements.title.textContent =
            `Claim ${packet.claim_id}`;

        elements.status.textContent =
            readable(packet.status);

        elements.status.dataset.state =
            packet.status;

        elements.summary.replaceChildren();

        addCard(
            "Participant",
            readable(packet.participant_id)
        );

        addCard(
            "Total claimed",
            money(packet.total_claimed_usd)
        );

        addCard(
            "Expense lines",
            packet.lines.length
        );

        addCard(
            "Unresolved findings",
            packet.baseline_ready
                ? packet.unresolved_findings.length
                : "Not initialised"
        );

        addCard(
            "Verified baseline",
            packet.baseline_ready
                ? "Initialised"
                : "Required"
        );

        addCard(
            "Final human decision",
            packet.finalised
                ? readable(packet.status)
                : "Pending"
        );

        renderLines(
            packet.lines,
            packet.baseline_ready
        );

        renderFindings(packet);

        renderSecurity(packet);

        renderCorrections(packet);

        renderDecisionHistory(packet);

        renderReviewControls(packet);

        renderDecisionControls(packet);

        elements.content.hidden = false;
    }

    async function loadPacket() {

        const claimId = elements.select.value;

        clearPacket();

        if (!claimId) {

            message("Select a claim to continue.");

            return;
        }

        message(`Loading claim ${claimId}...`);

        const packet = await request(
            `/claims/${encodeURIComponent(claimId)}/packet`
        );

        if (
            packet.claim_id !== claimId ||
            !Array.isArray(packet.lines) ||
            !Array.isArray(packet.findings) ||
            !Array.isArray(packet.unresolved_findings) ||
            !Array.isArray(packet.security_flags) ||
            !Array.isArray(packet.corrections) ||
            !Array.isArray(packet.decisions) ||
            typeof packet.baseline_ready !== "boolean" ||
            typeof packet.finalised !== "boolean" ||
            typeof packet.workflow_enabled !== "boolean"
        ) {

            throw new Error(
                "Invalid claim workflow response."
            );
        }

        state.packet = packet;

        renderPacket(packet);

        if (!packet.baseline_ready && !packet.finalised) {

            message(
                "Verified baseline required. Initialise baselines to continue."
            );

        } else {

            message(
                `Current persisted claim ${claimId} loaded.`,
                "success"
            );
        }
    }


    // ====================================================
    // 10. EXPLICIT BASELINE INITIALISATION
    // ====================================================

    async function initialiseBaselines() {

        clearPacket();

        message("Initialising verified claim baselines...");

        await request(
            "/findings/load",
            {method: "POST"}
        );

        await loadPacket();

        message(
            "Baseline initialisation completed. Current claim refreshed.",
            "success"
        );
    }


    // ====================================================
    // 11. WORKSPACE EVENT HANDLERS
    // ====================================================

    elements.select.addEventListener(
        "change",
        () => runTask(loadPacket)
    );

    elements.refresh.addEventListener(
        "click",
        () => runTask(loadPacket)
    );

    elements.load.addEventListener(
        "click",
        () => runTask(initialiseBaselines)
    );


    // ====================================================
    // 12. INITIAL WORKSPACE LOAD
    // ====================================================

    runTask(loadClaims);

})();
