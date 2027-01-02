# Wave 8 Design Note — k6 Load Testing, EKS Manifests & AWS Terraform

- **Branch:** `wave8/load-k8s-terraform` (from `origin/main` `2bb2138`)
- **Goal:** Provide reproducible production-grade load testing (`simulation/`), Kubernetes **EKS** deployment manifests (`k8s/`), **AWS Terraform** IaC (`aws/`), and automated zero-spend CI validation (`ci-wave8.yml`: `kubeconform`, `terraform fmt -check`, `terraform validate`).

## Highlights
- **No real secrets anywhere:** `k8s/02-secret.template.yaml` uses `REPLACE_ME_*` placeholders only; `aws/variables.tf` takes sensitive values via runtime vars / AWS Secrets Manager.
- **Performance-first topology:**
  - `k8s/03-backend.yaml`: HPA `2 -> 10` pods, `uvloop`/`httptools`, readiness/liveness probes, `workload=api` node selector.
  - `k8s/05-admin-panel.yaml`: `ClusterIP` only (intentionally excluded from public Ingress!).
  - `aws/main.tf`: dedicated private subnets for **RDS PostgreSQL 17** and **ElastiCache Redis 7**, encrypted **S3** model/report bucket with full public access block, and **EKS** cluster with two managed node groups (`api` I/O pool + `engine` compute-optimized pool for Stockfish / `CMW1`).
- **Load testing (`simulation/k6-load-test.js`):** measures p50/p95/p99 latency and error rates across `/health`, `/analysis/engine`, `/analysis/nn`, and `/rooms/ws/{room_id}`.
