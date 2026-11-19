output "service_url" {
  value = google_cloud_run_v2_service.api.uri
}

output "bucket_name" {
  value = google_storage_bucket.docs.name
}

output "service_account_email" {
  value = google_service_account.run.email
}
