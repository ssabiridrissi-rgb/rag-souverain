# Déploiement Kubernetes (Minikube)

Le même système que le Docker Compose, dans un cluster : un Deployment et un Service par composant,
des volumes persistants pour les données, et Argo CD pour la livraison continue.

| Fichier | Contenu |
|---------|---------|
| `base/namespace.yaml` | namespace `rag-souverain` |
| `base/config.yaml` | ConfigMap : réglages partagés (mêmes clés que `.env.example`) |
| `base/storage.yaml` | 4 PersistentVolumeClaims : MinIO 10 Gi, Qdrant 5 Gi, Redis 1 Gi, modèles Ollama 15 Gi |
| `base/redis.yaml`, `minio.yaml`, `qdrant.yaml`, `ollama.yaml` | services d'infrastructure + Jobs d'initialisation (bucket et événements MinIO, téléchargement des modèles) |
| `base/apps.yaml` | nos 3 images (worker, API, interface) + Ingress `souverain.local` |
| `base/kustomization.yaml` | assemble tous les manifests dans le namespace `rag-souverain` |
| `kustomization.yaml` | variante Minikube : la base avec les images locales (tag `local`) |
| `minikube-images.sh` | construit nos 4 images (worker, API, interface, MinIO) et les charge dans Minikube |
| `overlays/ghcr/` | variante « vrai cluster » : mêmes manifests, images publiées sur GHCR par la CI |
| `argocd/application.yaml` | application Argo CD qui synchronise `overlays/ghcr` depuis `main` |
| `secrets.example.sh` | crée les secrets (identifiants MinIO, clés API), jamais versionnés |

Dans le cluster, Ollama tourne sur CPU : le LLM est `qwen2.5:3b`, plus léger que celui du développement.

**MinIO** ne publie plus d'images Docker (septembre 2026) : on construit la nôtre depuis les sources
officielles (`deploy/compose/minio/Dockerfile`), aux mêmes versions. Elle sert au serveur et au Job d'initialisation.

## Déployer sur Minikube

Prévoir au moins 10 Go de mémoire pour Docker Desktop (Réglages → Resources), et arrêter la pile Compose
pendant la démo (`docker compose down` dans `deploy/compose`, les données restent dans les volumes).

```bash
minikube start --cpus 4 --memory 10g --disk-size 40g
minikube addons enable ingress

# 1. Construire nos images et les charger dans Minikube (5 à 10 min la première fois)
sh deploy/k8s/minikube-images.sh

# 2. Namespace et secrets
kubectl create namespace rag-souverain
sh deploy/k8s/secrets.example.sh

# 3. Tout appliquer
kubectl apply -k deploy/k8s
kubectl -n rag-souverain get pods -w        # tout doit passer en Running / Completed
```

Le Job `ollama-pull-models` télécharge `bge-m3` et `qwen2.5:3b` (environ 3 Go) : compter quelques minutes.

**Charger le corpus** dans le cluster :

```bash
kubectl -n rag-souverain port-forward svc/api 8000:8000 &
python3 scripts/load_corpus.py --key dev-admin-key
kubectl -n rag-souverain logs deploy/ingestion-worker -f    # attendre "Listening for events"
```

**Ouvrir l'interface** : `kubectl -n rag-souverain port-forward svc/ui 3000:8080`, puis http://localhost:3000.
Avec l'Ingress : ajouter `127.0.0.1 souverain.local` à `/etc/hosts`, lancer `minikube tunnel`, puis ouvrir
http://souverain.local.

## Vrai cluster et livraison continue avec Argo CD

La CI publie les 4 images sur GHCR à chaque fusion dans `main`. Pour un cluster qui les télécharge :

1. les images publiques `ghcr.io/ssabiridrissi-rgb/rag-souverain-*` sont déjà référencées dans
   `overlays/ghcr/kustomization.yaml`, et le dépôt dans `argocd/application.yaml` (pour un fork : changer le compte) ;
2. installer Argo CD et créer l'application :

```bash
kubectl create namespace argocd
kubectl apply -n argocd --server-side --force-conflicts -f https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml
kubectl apply -f deploy/k8s/argocd/application.yaml
```

À partir de là, chaque fusion dans `main` qui modifie `deploy/k8s` est appliquée automatiquement au cluster.

## Vérifier

```bash
kubectl kustomize deploy/k8s | grep image:            # images utilisées
kubectl -n rag-souverain get pvc                     # 4 volumes Bound
kubectl -n rag-souverain logs job/minio-init         # bucket et règle d'événements créés
kubectl -n rag-souverain logs job/ollama-pull-models # modèles téléchargés
kubectl -n rag-souverain logs deploy/ingestion-worker -f
```
