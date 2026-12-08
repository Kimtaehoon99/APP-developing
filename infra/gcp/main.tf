terraform {

  required_version = ">= 1.10, < 2.0"
  required_providers {

    google = {
      source = "hashicorp/google", version = "~> 7.0"
    }


  }


}

provider "google" {
  project = var.project_id
  region  = var.region
}


variable "project_id" {
  type = string
}

variable "region" {
  type    = string
  default = "asia-northeast3"
}

variable "prefix" {
  type    = string
  default = "rn-lounge"
}

variable "image" {
  type    = string
  default = ""
}

variable "deploy_jobs" {
  type    = bool
  default = false
  validation {
    condition     = !var.deploy_jobs || startswith(var.image, "asia-northeast3-docker.pkg.dev/")
    error_message = "Deploying jobs requires a Seoul Artifact Registry image."
  }
}

variable "deploy_app" {

  type    = bool
  default = false
  validation {

    condition     = !var.deploy_app || (var.deploy_jobs && startswith(var.image, "asia-northeast3-docker.pkg.dev/") && var.alert_email != "")
    error_message = "App deployment requires jobs, a Seoul Artifact Registry image and an alert email."

  }


}

variable "warm_instances" {
  type    = number
  default = 0
}

variable "high_availability" {
  type    = bool
  default = false
}

variable "alert_email" {
  type    = string
  default = ""
}

variable "billing_account" {
  type    = string
  default = ""
}

variable "budget_amount" {
  type    = number
  default = 200000
}

variable "budget_currency" {
  type    = string
  default = "KRW"
}


locals {

  services = toset(["run.googleapis.com", "sqladmin.googleapis.com", "secretmanager.googleapis.com", "artifactregistry.googleapis.com", "cloudscheduler.googleapis.com", "monitoring.googleapis.com", "billingbudgets.googleapis.com", "logging.googleapis.com", "storage.googleapis.com", "iam.googleapis.com", "cloudresourcemanager.googleapis.com"])
  socket   = "/cloudsql/${google_sql_database_instance.main.connection_name}"

}

resource "google_project_service" "required" {

  for_each           = local.services
  service            = each.key
  disable_on_destroy = false

}

resource "google_artifact_registry_repository" "images" {

  location      = var.region
  repository_id = var.prefix
  format        = "DOCKER"
  depends_on    = [google_project_service.required]

}

resource "google_service_account" "api" {
  depends_on   = [google_project_service.required]
  account_id   = "${var.prefix}-api"
  display_name = "RN application and maintenance"
}

resource "google_service_account" "migration" {
  depends_on   = [google_project_service.required]
  account_id   = "${var.prefix}-migrate"
  display_name = "RN migration only"
}

resource "google_service_account" "scheduler" {
  depends_on   = [google_project_service.required]
  account_id   = "${var.prefix}-schedule"
  display_name = "RN retention scheduler"
}

resource "google_project_iam_member" "sql_client" {
  project = var.project_id

  for_each = {
    api = google_service_account.api.email, migration = google_service_account.migration.email
  }

  role       = "roles/cloudsql.client"
  member     = "serviceAccount:${each.value}"
  depends_on = [google_project_service.required]

}

resource "google_sql_database_instance" "main" {

  name                = "${var.prefix}-pg"
  database_version    = "POSTGRES_16"
  region              = var.region
  deletion_protection = true
  settings {

    tier                  = "db-custom-1-3840"
    edition               = "ENTERPRISE"
    availability_type     = var.high_availability ? "REGIONAL" : "ZONAL"
    disk_type             = "PD_SSD"
    disk_size             = 20
    disk_autoresize       = true
    disk_autoresize_limit = 100
    ip_configuration {

      ipv4_enabled = true
      ssl_mode     = "ENCRYPTED_ONLY"
      # No authorized networks: access only through the IAM-authenticated SQL proxy.

    }

    backup_configuration {

      enabled                        = true
      start_time                     = "18:00"
      point_in_time_recovery_enabled = true
      transaction_log_retention_days = 7
      backup_retention_settings {
        retained_backups = 7
        retention_unit   = "COUNT"
      }


    }

    database_flags {
      name  = "log_statement"
      value = "none"
    }

    database_flags {
      name  = "log_min_error_statement"
      value = "panic"
    }

    database_flags {
      name  = "log_error_verbosity"
      value = "terse"
    }
    database_flags {
      name  = "statement_timeout"
      value = "5000"
    }


  }

  lifecycle {
    prevent_destroy = true
  }

  depends_on = [google_project_service.required]

}



resource "google_storage_bucket" "evidence" {
  depends_on = [google_project_service.required]

  name                        = "${var.project_id}-${var.prefix}-evidence"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  soft_delete_policy {
    retention_duration_seconds = 0
  }

  versioning {
    enabled = false
  }

  lifecycle_rule {
    condition {
      age = 7
    }

    action {
      type = "Delete"
    }

  }


}

resource "google_storage_bucket_iam_member" "private_objects" {

  bucket = google_storage_bucket.evidence.name
  role   = "roles/storage.objectUser"
  member = "serviceAccount:${google_service_account.api.email}"

}

resource "google_secret_manager_secret" "database" {

  for_each  = toset(["app", "owner"])
  secret_id = "${var.prefix}-${each.key}-database-url"
  replication {
    auto {

    }

  }

  depends_on = [google_project_service.required]

}

resource "google_secret_manager_secret_iam_member" "api_database" {

  secret_id = google_secret_manager_secret.database["app"].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.api.email}"

}

resource "google_secret_manager_secret_iam_member" "migration_database" {

  for_each  = google_secret_manager_secret.database
  secret_id = each.value.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.migration.email}"

}

resource "google_cloud_run_v2_job" "migration" {

  count    = var.deploy_jobs ? 1 : 0
  name     = "${var.prefix}-migrate"
  location = var.region
  template {
    template {

      service_account = google_service_account.migration.email
      max_retries     = 0
      timeout         = "300s"
      volumes {
        name = "cloudsql"
        cloud_sql_instance {
          instances = [google_sql_database_instance.main.connection_name]
        }

      }

      containers {

        image   = var.image
        command = ["python"]
        args    = ["-m", "production.bootstrap_roles"]
        resources {
          limits = {
            cpu = "1", memory = "512Mi"
          }

        }

        volume_mounts {
          name       = "cloudsql"
          mount_path = "/cloudsql"
        }

        env {
          name = "DATABASE_URL"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.database["owner"].secret_id
              version = "latest"
            }

          }

        }

        env {
          name = "APP_DATABASE_URL"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.database["app"].secret_id
              version = "latest"
            }

          }

        }


      }


    }

  }

  depends_on = [google_project_iam_member.sql_client, google_secret_manager_secret_iam_member.migration_database]

}

resource "google_cloud_run_v2_job" "maintenance" {

  count    = var.deploy_jobs ? 1 : 0
  name     = "${var.prefix}-maintenance"
  location = var.region
  template {
    template {

      service_account = google_service_account.api.email
      max_retries     = 3
      timeout         = "300s"
      volumes {
        name = "cloudsql"
        cloud_sql_instance {
          instances = [google_sql_database_instance.main.connection_name]
        }

      }

      containers {

        image   = var.image
        command = ["python"]
        args    = ["-m", "production.cli", "maintenance"]
        resources {
          limits = {
            cpu = "1", memory = "512Mi"
          }

        }

        volume_mounts {
          name       = "cloudsql"
          mount_path = "/cloudsql"
        }

        env {
          name = "DATABASE_URL"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.database["app"].secret_id
              version = "latest"
            }

          }

        }

        env {
          name  = "EVIDENCE_BUCKET"
          value = google_storage_bucket.evidence.name
        }

        env {
          name  = "APP_ENV"
          value = "production"
        }


      }


    }

  }

  depends_on = [google_project_iam_member.sql_client, google_secret_manager_secret_iam_member.api_database, google_storage_bucket_iam_member.private_objects]

}

resource "google_cloud_run_v2_job_iam_member" "scheduler" {

  count    = var.deploy_jobs ? 1 : 0
  name     = google_cloud_run_v2_job.maintenance[0].name
  location = var.region
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.scheduler.email}"

}

resource "google_cloud_scheduler_job" "maintenance" {

  count     = var.deploy_jobs ? 1 : 0
  name      = "${var.prefix}-retention"
  region    = var.region
  schedule  = "0 * * * *"
  time_zone = "Asia/Seoul"
  http_target {

    http_method = "POST"
    uri         = "https://run.googleapis.com/v2/projects/${var.project_id}/locations/${var.region}/jobs/${google_cloud_run_v2_job.maintenance[0].name}:run"
    oauth_token {
      service_account_email = google_service_account.scheduler.email
      scope                 = "https://www.googleapis.com/auth/cloud-platform"
    }


  }

  depends_on = [google_cloud_run_v2_job_iam_member.scheduler]

}

resource "google_cloud_run_v2_service" "api" {

  count    = var.deploy_app ? 1 : 0
  name     = "${var.prefix}-api"
  location = var.region
  ingress  = "INGRESS_TRAFFIC_ALL"
  template {

    service_account                  = google_service_account.api.email
    max_instance_request_concurrency = 8
    timeout                          = "30s"
    scaling {
      min_instance_count = var.warm_instances
      max_instance_count = 3
    }

    volumes {
      name = "cloudsql"
      cloud_sql_instance {
        instances = [google_sql_database_instance.main.connection_name]
      }

    }

    containers {

      image = var.image
      resources {
        limits = {
          cpu = "1", memory = "1Gi"
        }

        cpu_idle          = true
        startup_cpu_boost = true
      }

      volume_mounts {
        name       = "cloudsql"
        mount_path = "/cloudsql"
      }

      env {
        name = "DATABASE_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.database["app"].secret_id
            version = "latest"
          }

        }

      }

      env {
        name  = "EVIDENCE_BUCKET"
        value = google_storage_bucket.evidence.name
      }

      env {
        name  = "APP_ENV"
        value = "production"
      }

      env {
        name  = "DB_POOL_MAX"
        value = "6"
      }

      env {
        name  = "TRUSTED_PROXY_HOPS"
        value = "1"
      }

      startup_probe {
        initial_delay_seconds = 0
        period_seconds        = 10
        failure_threshold     = 6
        timeout_seconds       = 5
        http_get {
          path = "/health"
          port = 8080
        }

      }

      liveness_probe {
        period_seconds    = 30
        failure_threshold = 3
        timeout_seconds   = 5
        http_get {
          path = "/health"
          port = 8080
        }

      }


    }


  }

  depends_on = [google_project_iam_member.sql_client, google_secret_manager_secret_iam_member.api_database, google_storage_bucket_iam_member.private_objects]

}

resource "google_cloud_run_v2_service_iam_member" "public_api" {

  count    = var.deploy_app ? 1 : 0
  name     = google_cloud_run_v2_service.api[0].name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers"

}

resource "google_monitoring_notification_channel" "email" {

  count        = var.alert_email == "" ? 0 : 1
  display_name = "RN operator"
  type         = "email"
  labels = {
    email_address = var.alert_email
  }

  depends_on = [google_project_service.required]

}

resource "google_monitoring_alert_policy" "latency" {

  count                 = var.deploy_app ? 1 : 0
  display_name          = "RN warm/request latency p95 exceeds 500ms"
  combiner              = "OR"
  notification_channels = [google_monitoring_notification_channel.email[0].id]
  conditions {

    display_name = "Cloud Run request latency"
    condition_threshold {

      filter          = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"${var.prefix}-api\" AND metric.type = \"run.googleapis.com/request_latencies\""
      comparison      = "COMPARISON_GT"
      threshold_value = 500
      duration        = "300s"
      aggregations {
        alignment_period     = "300s"
        per_series_aligner   = "ALIGN_PERCENTILE_95"
        cross_series_reducer = "REDUCE_MAX"
      }


    }


  }


}

resource "google_billing_budget" "monthly" {

  count           = var.billing_account == "" ? 0 : 1
  billing_account = var.billing_account
  display_name    = "RN monthly cost alert (NOT a hard cap)"
  budget_filter {
    projects = ["projects/${data.google_project.current.number}"]
  }

  amount {
    specified_amount {
      currency_code = var.budget_currency
      units         = tostring(var.budget_amount)
    }

  }

  threshold_rules {
    threshold_percent = 0.5
  }

  threshold_rules {
    threshold_percent = 0.9
  }

  threshold_rules {
    threshold_percent = 1.0
  }


}

data "google_project" "current" {
  project_id = var.project_id
}

output "api_url" {
  value = try(google_cloud_run_v2_service.api[0].uri, null)
}

output "database_instance" {
  value = google_sql_database_instance.main.name
}

output "database_connection_name" {
  value = google_sql_database_instance.main.connection_name
}

output "evidence_bucket" {
  value = google_storage_bucket.evidence.name
}

output "registry" {
  value = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.images.repository_id}"
}


# Platform request logs can contain search query strings. Keep application aggregate
# status/latency logs and Cloud Run metrics, but do not retain automatic URL logs.
resource "google_logging_project_exclusion" "request_urls" {
  depends_on  = [google_project_service.required]
  name        = "rn-request-url-privacy"
  description = "Avoid retaining patient or colleague names accidentally placed in search URLs"
  filter      = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"${var.prefix}-api\" AND log_id(\"run.googleapis.com/requests\")"
}
