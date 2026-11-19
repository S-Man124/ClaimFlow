locals {
  image = var.image != "" ? var.image : "${var.region}-docker.pkg.dev/${var.project_id}/claimflow/claimflow-api:latest"

  apis = [
    "run.googleapis.com",
    "artifactregistry.googleapis.com",
    "cloudbuild.googleapis.com",
    "firestore.googleapis.com",
    "secretmanager.googleapis.com",
    "storage.googleapis.com",
    "iam.googleapis.com",
  ]
}

resource "google_project_service" "apis" {
  for_each           = toset(local.apis)
  service            = each.value
  disable_on_destroy = false
}

# Service account the backend runs as (least privilege)
resource "google_service_account" "run" {
  account_id   = "claimflow-run"
  display_name = "ClaimFlow Cloud Run service account"
  depends_on   = [google_project_service.apis]
}

resource "google_project_iam_member" "run_firestore" {
  project = var.project_id
  role    = "roles/datastore.user"
  member  = "serviceAccount:${google_service_account.run.email}"
}

resource "google_artifact_registry_repository" "images" {
  #checkov:skip=CKV_GCP_84: Google-managed encryption is accepted for the synthetic-data demo; a customer-managed key needs Cloud KMS and is a production decision for the security review.
  location      = var.region
  repository_id = "claimflow"
  format        = "DOCKER"
  depends_on    = [google_project_service.apis]
}

# Private bucket for receipts, claim documents and reviewer packets
resource "google_storage_bucket" "docs" {
  name                        = "${var.project_id}-claimflow-docs"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false

  versioning {
    enabled = true
  }

  logging {
    log_bucket = google_storage_bucket.access_logs.name
  }

  depends_on = [google_project_service.apis]
}

resource "google_storage_bucket_iam_member" "run_docs" {
  bucket = google_storage_bucket.docs.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.run.email}"
}

resource "google_firestore_database" "default" {
  name        = "(default)"
  location_id = var.firestore_location
  type        = "FIRESTORE_NATIVE"
  depends_on  = [google_project_service.apis]
}

# Secrets: only the containers are created here. Values are added by hand,
# so no secret ever lands in the code or the Terraform state.
resource "google_secret_manager_secret" "demo_api_key" {
  secret_id = "claimflow-demo-api-key"

  replication {
    auto {}
  }

  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret" "nvidia_api_key" {
  secret_id = "nvidia-api-key"

  replication {
    auto {}
  }

  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_iam_member" "run_demo_key" {
  secret_id = google_secret_manager_secret.demo_api_key.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.run.email}"
}

resource "google_secret_manager_secret_iam_member" "run_nvidia_key" {
  secret_id = google_secret_manager_secret.nvidia_api_key.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.run.email}"
}

resource "google_cloud_run_v2_service" "api" {
  name                = "claimflow-api"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false

  template {
    service_account = google_service_account.run.email

    scaling {
      min_instance_count = 0
      max_instance_count = 2
    }

    containers {
      image = local.image

      ports {
        container_port = 8080
      }

      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }

      # The backend reads this one today. The NVIDIA key is mounted
      # the same way once the backend code uses it.
      env {
        name = "CLAIMFLOW_DEMO_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.demo_api_key.secret_id
            version = "latest"
          }
        }
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
      }
    }
  }

  depends_on = [
    google_secret_manager_secret_iam_member.run_demo_key,
    google_firestore_database.default,
  ]
}

resource "google_cloud_run_v2_service_iam_member" "public" {
  count    = var.allow_public_access ? 1 : 0
  name     = google_cloud_run_v2_service.api.name
  location = google_cloud_run_v2_service.api.location
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# Receives access logs for the documents bucket
resource "google_storage_bucket" "access_logs" {
  #checkov:skip=CKV_GCP_62: This is the log destination; logging it would be circular.
  #checkov:skip=CKV_GCP_78: Log objects are write-once, so versioning adds no protection and would keep expired logs beyond the 90-day delete rule.
  name                        = "${var.project_id}-claimflow-access-logs"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false

  lifecycle_rule {
    condition {
      age = 90
    }
    action {
      type = "Delete"
    }
  }

  depends_on = [google_project_service.apis]
}

# Lets Cloud Storage write its access logs into that bucket
resource "google_storage_bucket_iam_member" "log_writer" {
  bucket = google_storage_bucket.access_logs.name
  role   = "roles/storage.objectCreator"
  member = "group:cloud-storage-analytics@google.com"
}
