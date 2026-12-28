# Incident Intelligence Platform — Kubernetes & CI/CD Orchestration

A containerized three-tier web application demonstrating Kubernetes
orchestration, application scalability, fault tolerance, infrastructure
automation and continuous deployment.

Developed as part of the Master 2 Artificial Intelligence
and Data Engineering program at Lebanese University.

This project extends the [Incident Intelligence DevOps Platform](https://github.com/amarfarshoukh/Incident-Intelligence-DevOps)
with Kubernetes-based deployment and automated application management.

## Application Architecture

| Component               | Technology             |
| ----------------------- | ---------------------- |
| Frontend                | React.js, Nginx        |
| Backend                 | Node.js, Express.js    |
| Database                | PostgreSQL             |
| Containerization        | Docker, Docker Compose |
| Container Registry      | Docker Hub             |
| Container Orchestration | Kubernetes             |
| Local Kubernetes        | Minikube               |
| Linux Kubernetes        | K3s                    |
| Ingress Controller      | Traefik                |
| Package Management      | Helm                   |
| CI/CD                   | GitHub Actions         |
| Virtualization          | VirtualBox, Ubuntu     |

## Kubernetes Implementation

- Namespace-based resource organization.
- Deployments, Pods and ReplicaSets.
- ClusterIP and NodePort Services.
- PersistentVolumes and PersistentVolumeClaims.
- ConfigMaps and Secrets.
- Container health and readiness probes.
- CPU and memory resource management.
- Horizontal application scaling.
- Automatic Pod replacement and self-healing.
- Rolling updates and deployment rollbacks.
- Traefik Ingress and external application access.
- Reusable Helm charts.

## Deployment Environments

| Environment | Namespace  | Deployment Method       |
| ----------- | ---------- | ----------------------- |
| Windows     | m2-project | Minikube and kubectl    |
| Ubuntu VM   | m2-project | K3s and kubectl         |
| Ubuntu VM   | m2-helm    | Helm and GitHub Actions |

Each environment uses independent database storage.

## Scalability and Availability

The following Kubernetes capabilities were successfully tested:

| Feature            | Demonstrated Result                                   |
| ------------------ | ----------------------------------------------------- |
| Horizontal Scaling | Frontend scaled from 3 to 5, then 2 replicas          |
| Self-Healing       | Automatically replaced a deleted frontend Pod         |
| Rolling Updates    | Upgraded the frontend from V1 to V2                   |
| Rollback           | Successfully restored frontend V1                     |
| Persistent Storage | Preserved database data across Pod recreation         |
| API Connectivity   | Verified frontend, backend and database communication |

## Helm and CI/CD Automation

- Developed a reusable Helm chart with configurable application values.
- Automated Helm validation and deployment through GitHub Actions.
- Configured a self-hosted Linux deployment runner.
- Implemented namespace-restricted Kubernetes RBAC.
- Automated rollout verification and API health testing.
- Verified Helm release history and deployment revisions.
- Updated the Helm frontend replica count independently of the
  original K3s deployment.

## Project Structure

```text
.github/workflows/         CI/CD workflow
backend/                   Express.js API
frontend/                  React.js application
database/                  PostgreSQL schema and demonstration data
k8s/                       Kubernetes manifests
k8s/k3s/                   Traefik Ingress configuration
k8s/ci/                    Runner RBAC configuration
helm/incident-intelligence/ Reusable Helm chart
docs/                      Technical documentation
docker-compose.yml         Local container orchestration
.env.example               Environment configuration template
```

## Getting Started

### Prerequisites

- Docker and Docker Compose
- Git
- Minikube and kubectl for local Kubernetes deployment
- Helm and K3s for advanced deployment

### Clone the Repository

```bash
git clone https://github.com/amarfarshoukh/Incident-Intelligence-Kubernetes.git
cd Incident-Intelligence-Kubernetes
```

Create a local `.env` file using `.env.example` as a template
and configure the required database credentials.

### Build and Start Locally

```bash
docker compose -p incident-kubernetes up -d --build
```

### Verify Services

```bash
docker compose -p incident-kubernetes ps
```

Application: http://localhost:8080

API Health Check: http://localhost:8080/api/health

### Stop the Application

```bash
docker compose -p incident-kubernetes down
```

## Kubernetes Deployment

Start Minikube:

```bash
minikube start --driver=docker --cpus=3 --memory=4096
```

Verify the cluster:

```bash
kubectl get nodes
minikube status
```

Kubernetes manifests are provided in the `k8s/` directory.
Database and container registry Secrets must be provisioned
before deploying the application.

The original deployment used private Docker Hub images.
Authenticated registry access or appropriately built and
configured local images are required.

Once deployed, inspect application resources:

```bash
kubectl get all -n m2-project
kubectl get pvc -n m2-project
```

Validate the Helm chart:

```bash
helm lint ./helm/incident-intelligence
```

## Security Considerations

- Kubernetes Secrets for sensitive configuration.
- Namespace-restricted role-based access control.
- Temporary Kubernetes authentication credentials.
- Protected local kubeconfig files.
- Non-root backend container execution.
- Private container image repositories.
- Read-only GitHub workflow token permissions.
- Pinned GitHub Actions dependencies.
- Environment files excluded from version control.
- Internal database communication.
- Health checks and resource limits.
- Database initialized with 1,000 synthetic demonstration records.

## Project Status

The application was successfully deployed and tested using Docker Compose,
Minikube, K3s, Helm and GitHub Actions.

The project demonstrates a complete academic DevOps lifecycle,
from containerization to automated Kubernetes deployment.

The deployment environments are local demonstration environments,
not a publicly hosted production service.

## Technologies

Docker · Kubernetes · Minikube · K3s · Helm · Traefik
· GitHub Actions · Docker Hub · Linux · VirtualBox · Git
· React.js · Node.js · Express.js · PostgreSQL · Nginx

## Author

**Amar Masalkhi Farshoukh**

Telecommunications and Computer Engineer

Master 2 — Artificial Intelligence & Data Engineering

Lebanese University
