variable "project_id" {
  type        = string
  description = "Google Cloud project ID"
}

variable "region" {
  type        = string
  description = "Region for Cloud Run, Artifact Registry and the bucket"
  default     = "africa-south1"
}

variable "firestore_location" {
  type        = string
  description = "Firestore location. Cannot be changed after creation."
  default     = "africa-south1"
}

variable "image" {
  type        = string
  description = "Container image. Empty means the Artifact Registry default."
  default     = ""
}

variable "allow_public_access" {
  type        = bool
  description = "Let anyone call the API. Only for the synthetic-data demo."
  default     = false
}
