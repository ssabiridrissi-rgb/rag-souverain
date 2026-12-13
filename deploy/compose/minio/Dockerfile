# MinIO a retiré ses images publiques (minio/minio et minio/mc supprimées de Docker Hub,
# quay.io fermé aux téléchargements anonymes, septembre 2026).
# On reconstruit le serveur et le client mc depuis les sources officielles, aux mêmes
# versions qu'avant : même comportement, aucune image tierce.
# Construction en deux étapes : on compile avec l'image Go, puis on ne garde que les deux
# binaires dans une image Debian minimale (l'outillage Go ne part pas dans l'image finale).

# Étape 1 : compilation. Go sait compiler pour une autre architecture : on compile sur
# l'architecture de la machine (BUILDPLATFORM), pour celle de l'image visée (amd64 ou arm64).
FROM --platform=$BUILDPLATFORM golang:1.24-bookworm AS build
# Renseignés automatiquement par Docker selon la plateforme visée (ex. linux / arm64).
ARG TARGETOS
ARG TARGETARCH
# Versions figées : tags Git des dépôts officiels minio et mc.
ARG MINIO_RELEASE=RELEASE.2025-04-22T22-12-26Z
ARG MC_RELEASE=RELEASE.2025-04-16T18-13-26Z
# CGO_ENABLED=0 : binaires statiques, sans dépendance à la libc ;
# GOTOOLCHAIN=auto : Go télécharge la version qu'exige le go.mod si elle est plus récente.
ENV CGO_ENABLED=0 GOTOOLCHAIN=auto GOOS=$TARGETOS GOARCH=$TARGETARCH
WORKDIR /src
# Clone superficiel (--depth 1) du seul tag voulu ; -trimpath et -s -w retirent les chemins
# locaux et les symboles de débogage (binaires plus petits et reproductibles).
RUN git clone --depth 1 --branch "$MINIO_RELEASE" https://github.com/minio/minio.git \
 && cd minio && go build -trimpath -ldflags "-s -w" -o /out/minio .
RUN git clone --depth 1 --branch "$MC_RELEASE" https://github.com/minio/mc.git \
 && cd mc && go build -trimpath -ldflags "-s -w" -o /out/mc .

# Étape 2 : image finale.
FROM debian:bookworm-slim
# ca-certificates pour les connexions TLS, curl pour le healthcheck de docker-compose.yml.
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*
# Seuls les deux binaires compilés sont repris de l'étape 1.
COPY --from=build /out/minio /out/mc /usr/bin/
# Sécurité : MinIO ne tourne pas en root. On crée un utilisateur dédié (uid 10001),
# propriétaire du dossier /data où MinIO range les fichiers.
RUN useradd --create-home --uid 10001 minio && mkdir -p /data && chown minio:minio /data
USER minio
# 9000 : API S3, 9001 : console web.
EXPOSE 9000 9001
ENTRYPOINT ["minio"]
