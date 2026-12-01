# Incident Intelligence Kubernetes Platform

## AIDE 501 - DevOps Assignment 3

Lebanese University
Faculty of Science
Master 2 - AI and Data Engineering
Academic Year 2026-2027

## Project Overview

The Incident Intelligence Platform is a three-tier web application
for incident visualization, monitoring and analysis.

This project extends the application developed in DevOps Assignments
1 and 2 by implementing Kubernetes orchestration, application
scaling, self-healing, rolling updates, persistent storage,
Helm packaging and automated CI/CD deployment.

The application uses 1,000 synthetic demonstration incident records.
No confidential operational incident data is included.

## Application Architecture

- Frontend: React.js and Nginx
- Backend: Node.js and Express.js
- Database: PostgreSQL
- Containerization: Docker and Docker Compose
- Container Registry: Docker Hub
- Version Control: Git and GitHub
- Local Kubernetes: Minikube
- Linux Kubernetes: K3s on Ubuntu VirtualBox
- Ingress Controller: Traefik
- Package Management: Helm
- CI/CD: GitHub Actions
- Deployment Runner: Self-hosted Linux runner

## Docker Images

The application images are stored in a private Docker Hub repository.

| Component | Image |
|---|---|
| Frontend V1 | amarfarshoukh/auth-app:k8s-frontend-v1 |
| Frontend V2 | amarfarshoukh/auth-app:k8s-frontend-v2 |
| Backend | amarfarshoukh/auth-app:k8s-backend-v1 |
| Database | amarfarshoukh/auth-app:k8s-database-v1 |

Authenticated registry access is required.

## Kubernetes Environments

| Environment | Namespace | Management |
|---|---|---|
| Windows Minikube | m2-project | kubectl and Minikube |
| Ubuntu K3s | m2-project | kubectl |
| Ubuntu Helm deployment | m2-helm | Helm and GitHub Actions |

Each environment uses independent database storage.

## Kubernetes Features

- Namespace-based organization
- Deployments, Pods and ReplicaSets
- ClusterIP and NodePort Services
- PersistentVolumes and PersistentVolumeClaims
- ConfigMaps and Secrets
- Container health probes
- Resource requests and limits
- Horizontal application scaling
- Automatic Pod replacement
- Rolling updates and rollbacks
- Traefik Ingress
- Configurable Helm charts
- Automated Kubernetes deployment

## Application Scaling

The Minikube deployment demonstrates frontend scaling:

3 replicas -> 5 replicas -> 2 replicas.

Self-healing was verified by deleting a frontend Pod and observing
Kubernetes automatically create a replacement.

Rolling updates were demonstrated using frontend versions V1 and V2,
followed by a successful rollback to V1.

## Project Structure

    .github/workflows/
        kubernetes-cicd.yml

    frontend/
        Dockerfile
        nginx.conf

    backend/
        Dockerfile

    database/
        Dockerfile
        schema.sql
        seed.sql

    k8s/
        namespace.yaml
        configmap.yaml
        database-pvc.yaml
        database-deployment.yaml
        database-service.yaml
        backend-deployment.yaml
        backend-service.yaml
        frontend-deployment.yaml
        frontend-service.yaml
        k3s/
            ingress.yaml
        ci/
            runner-rbac.yaml

    helm/
        incident-intelligence/
            Chart.yaml
            values.yaml
            charts/
            templates/

    docker-compose.yml
    docker-compose.images.yml
    .env.example
    .gitignore
    README.md

## Local Docker Execution

Create a local .env file using .env.example and configure
the required database credentials.

Build and start the application:

    docker compose -p incident-kubernetes up -d --build

Verify the containers:

    docker compose -p incident-kubernetes ps

Application:

    http://localhost:8080

API health endpoint:

    http://localhost:8080/api/health

Stop the application without deleting persistent storage:

    docker compose -p incident-kubernetes down

## Minikube Deployment

Start the local Kubernetes cluster:

    minikube start --driver=docker --cpus=3 --memory=4096

Verify the cluster:

    kubectl get nodes
    minikube status

Inspect application resources:

    kubectl get all -n m2-project
    kubectl get pvc -n m2-project

Access the deployed frontend:

    minikube service frontend -n m2-project --url

The Kubernetes manifests are available in the k8s directory.
Database and registry Secrets must be provisioned separately.

## K3s Deployment

K3s is installed on an Ubuntu virtual machine using VirtualBox.

Verify the Kubernetes environment:

    sudo systemctl is-active k3s
    sudo kubectl get nodes
    sudo kubectl get all -n m2-project

The application is accessible from the Windows host through
VirtualBox NAT port forwarding and Traefik Ingress.

Application:

    http://127.0.0.1:8080

API:

    http://127.0.0.1:8080/api/health

## Helm Deployment

The reusable Helm chart supports configurable:

- Container repositories and image tags
- Replica counts
- Service types and ports
- Environment variables
- Persistent storage
- Existing Kubernetes Secrets
- Ingress hostname
- Application configuration

Validate the Helm chart:

    helm lint ./helm/incident-intelligence

Verify the deployed Helm release:

    sudo helm --kubeconfig /etc/rancher/k3s/k3s.yaml list -n m2-helm

Application:

    http://helm.incident.local:8080

API:

    http://helm.incident.local:8080/api/health

The Windows hosts file maps helm.incident.local to 127.0.0.1.
VirtualBox forwards host port 8080 to guest port 80.

The Helm deployment uses independent database storage and
credentials within the m2-helm namespace.

## GitHub Actions CI/CD

The workflow is configured to execute on:

- Pushes to the main branch
- Manual workflow dispatch

The deployment uses a self-hosted GitHub Actions runner
installed inside the Ubuntu virtual machine.

Pipeline stages:

1. Repository checkout
2. Deployment environment verification
3. Helm chart validation
4. Kubernetes permission verification
5. Automated Helm upgrade
6. Kubernetes rollout verification
7. Deployment resource inspection
8. API and database connectivity testing
9. Helm deployment history verification

The successful CI/CD deployment changed the Helm frontend
replica count from three to two while preserving the original
K3s deployment and its three frontend replicas.

## Security Considerations

- Private source code repository
- Private Docker image repository
- Sensitive environment files excluded from Git
- Kubernetes Secrets for application credentials
- Separate non-administrator GitHub runner user
- Namespace-restricted Kubernetes RBAC
- Temporary Kubernetes authentication tokens
- Protected local kubeconfig
- SHA-pinned GitHub Actions dependency
- Read-only GitHub workflow token permissions
- Non-root backend container
- Internal database communication
- Container health checks
- Synthetic demonstration data

The deployment is intended for an isolated academic environment.
Local application access uses HTTP rather than production HTTPS.
Runner credentials require renewal when they expire.

## Project Status

All eleven sections of DevOps Assignment 3 have been implemented
and tested.

The application has been successfully deployed using Docker Compose,
Minikube, K3s and Helm, with an operational GitHub Actions
CI/CD deployment pipeline.

## Author

Kamar Farshoukh
