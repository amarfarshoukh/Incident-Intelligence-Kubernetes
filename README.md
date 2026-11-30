# Incident Intelligence Kubernetes Platform

## AIDE 501 - DevOps Assignment 3

Lebanese University
Master 2 - AI and Data Engineering
Academic Year 2026-2027

## Project Overview

The Incident Intelligence Platform is a three-tier web application
for incident visualization, monitoring and analysis.

This project demonstrates the deployment, management, scaling and
automation of a containerized application using Kubernetes.

## Application Architecture

- Frontend: React.js and Nginx
- Backend: Node.js and Express.js
- Database: PostgreSQL and PostGIS
- Containerization: Docker and Docker Compose
- Container Registry: Docker Hub
- Version Control: Git and GitHub

## Kubernetes Technologies

- Kubernetes
- kubectl
- Minikube
- K3s
- Helm Charts
- GitHub Actions

## Kubernetes Features

- Namespace isolation
- Deployments and Pods
- Kubernetes Services
- Persistent database storage
- ConfigMaps and Secrets
- Ingress
- Application scaling
- Self-healing
- Rolling updates
- Deployment rollbacks
- Automated CI/CD deployment

## Local Application Execution

Create a local .env file based on .env.example and configure
the required database credentials.

Build and start the application:

    docker compose -p incident-kubernetes up -d --build

Check the services:

    docker compose -p incident-kubernetes ps

Application URL:

    http://localhost:8080

API health endpoint:

    http://localhost:8080/api/health

Stop the application:

    docker compose -p incident-kubernetes down

## Security Considerations

- Private GitHub repository
- Private Docker Hub repository
- Environment variables excluded from Git
- Kubernetes Secrets for sensitive configuration
- Internal database communication
- Persistent database storage
- Container health checks

## Development Workflow

The project uses feature branches, meaningful commits and pull
requests to integrate changes into the main branch.

## Project Status

Kubernetes deployment and CI/CD integration are in progress.

## Author

Kamar Farshoukh
