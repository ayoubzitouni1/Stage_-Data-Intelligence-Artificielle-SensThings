# Plateforme d'analyse comportementale (V2) — Documentation technique

**Équipe :** AI & Data · **Statut :** V2 — règles + ML + risk scoring + XAI
**Prérequis de lecture :** `backend_docs/anomaly-engine.md` (V1, moteur de règles)

La V2 transforme le moteur d'anomalies en plateforme complète : feature
engineering, reconstruction de trajectoires, profils comportementaux par
appareil, Risk Score 0-100 explicable, timeline par appareil, modèles ML
enfichables (Isolation Forest, LOF, One-Class SVM, AutoEncoder), export de
datasets d'entraînement, et métriques d'évaluation.

---

## 1. Architecture

```
TelemetryEvent
    │
    ▼
AnomalyEngine (V1 — inchangé; les détecteurs ML s'y enregistrent comme règles)
    │ anomalies, état appareil (métriques)
    ▼
┌────────────────── app/services/analytics/ ───────────────────────────────┐
│ features.py    FeatureVector — LE contrat unique (20 features numériques)│
│                → ML, profils, risque, XAI, dataset lisent le MÊME vecteur │
│ trajectory.py  segments (coupés sur les trous de signal), stats mouvement│
│ timeline.py    flux unifié: télémétrie/anomalies/statuts/risque          │
│ profile.py     baseline par appareil (Welford en ligne, O(1) mémoire)    │
│ ml/            MLModel: fit/score/save/load + CDF empirique [0,1]        │
│ risk.py        RiskScorer: règles (décroissance expo) + ML + profil      │
│ explain.py     Explanation: facteurs règle + déviations vs baseline      │
│ dataset.py     lignes features + labels faibles → CSV / Parquet          │
│ evaluation.py  P/R/F1/FPR sur scénarios étiquetés + éval modèles         │
│ pipeline.py    AnalyticsPipeline — orchestre le tout par événement       │
└───────────────────────────────────────────────────────────────────────────┘
    │
    ├─► Mongo: anomalies, behavior_profiles, device_risk (worker upsert)
    └─► Redis devices:{client_id} — anomalies publiées AVEC leur explication
```

**Décisions structurantes :**

1. **FeatureVector = contrat unique.** Calculé une fois par événement dans
   `features.py` (ordre canonique `FEATURE_NAMES` — ne jamais réordonner,
   seulement ajouter). Élimine le *training/serving skew* : le modèle score
   exactement les nombres sur lesquels il a été entraîné. `MLModel.load()`
   refuse un modèle entraîné sur un autre layout de features.
2. **Un détecteur ML est une règle** (`MLDetectorRule`) : cooldowns,
   persistance, WebSocket, API, démo — zéro plomberie supplémentaire.
   Convention : `rule_id = ML_<nom>` ; le RiskScorer s'en sert pour attribuer
   ces détections au composant ML (jamais au composant règles).
3. **Dépendances ML optionnelles** (`requirements-ml.txt`) : le cœur
   analytics (features, profils, risque, timeline, XAI, CSV) est pur Python.
   sklearn/pandas ne sont requis que pour entraîner/scorer des modèles et
   l'export Parquet. L'image Docker prod n'est pas gonflée tant qu'aucun
   modèle n'est déployé.
4. **Normalisation par CDF empirique** : chaque modèle est calibré sur ses
   scores d'entraînement → un score 0.97 signifie « plus anormal que 97 % du
   trafic normal d'entraînement », comparable entre modèles et fusionnable
   dans le Risk Score.

## 2. Risk Score (0-100)

`risk = min(100, règles + ML + profil)` — composants rapportés séparément :

| Composant | Source | Poids max |
|---|---|---|
| `rule_component` | Anomalies déterministes récentes, pondérées par sévérité (low 6 / medium 14 / high 28 / critical 45), **décroissance exponentielle** (demi-vie 10 min) | non plafonné (cap global 100) |
| `ml_component` | max(score continu du pire modèle × 30, détections ML décayées), **plafonné à 30** — le ML ne peut jamais dominer le déterministe | 30 |
| `profile_component` | moyenne des \|z\| des 3 pires déviations vs la baseline de l'appareil (saturation z=6) | 20 |

Niveaux : `normal` < 30 ≤ `elevated` < 60 ≤ `high` < 85 ≤ `critical`.
Le score **s'auto-guérit** : sans nouvelle anomalie, la décroissance ramène
l'appareil vers `normal`.

## 3. Profils comportementaux

`BehaviorProfile` = moyenne/variance en ligne (algorithme de **Welford**,
numériquement stable, O(1) mémoire) pour 9 features comportementales
(`PROFILED_FEATURES`). Répond à : « cette valeur est-elle inhabituelle pour
CET appareil ? » (z-score). Garde-fou *cold start* : les déviations ne sont
exploitées qu'après 30 événements (`is_mature`). Sérialisable → collection
`behavior_profiles` (warm-start du worker au redémarrage).

## 4. Explainable AI

Chaque anomalie porte une `Explanation` : facteurs pondérés [0,1] issus de
(a) la règle (seuil vs observé — déterministe), (b) les déviations de
features vs la baseline de l'appareil (attribution model-agnostic, honnête,
sans dépendance SHAP). Le worker publie le résumé dans
`details.explanation` du message WebSocket ; la démo l'affiche au clic.

## 5. Entraîner et déployer un modèle

```bash
# 1. Exporter un dataset (démo: bouton "Dataset CSV"; prod: DatasetBuilder)
# 2. Entraîner (one-class, sur les lignes normales uniquement)
python -m app.services.analytics.ml.train --dataset dataset.csv --model all --out models/
# 3. Déployer: monter models/ dans le pod worker et définir
ANOMALY_ML_MODELS_DIR=/app/models
# Le worker charge les .joblib au démarrage — aucune modification de code.
```

Labels faibles : `anomaly_rules` vient des règles (colonne `label_source`
distingue `rules`/`human`). L'évaluation contre ces labels est un contrôle de
cohérence, PAS un benchmark (les labels viennent des règles que le ML doit
compléter). Le vrai signal qualité = revue humaine des détections ML.

⚠️ **Leçon apprise (démo)** : un IForest entraîné sur un envelope trop étroit
(une seule cadence, une seule zone) marque tout trafic normal légèrement
différent comme anormal. L'entraînement doit couvrir TOUTE la variabilité
normale (cadences, vitesses, pauses, niveaux batterie). Seuil de décision
démo : 0.995.

## 6. Endpoints API (dashboard, additifs)

| Endpoint | Rôle |
|---|---|
| `GET /api/v1/analytics/risk` | Snapshots de risque, tri décroissant (filtre `level`) |
| `GET /api/v1/analytics/risk/{device_id}` | Breakdown complet d'un appareil |
| `GET /api/v1/analytics/profile/{device_id}` | Baselines comportementales (mean/std/count) |
| `GET /api/v1/analytics/timeline/{device_id}` | Timeline fusionnée (anomalies + télémétrie) |

Permission `can_view_devices`, isolation client + clamp org_unit partout.
Le worker upserte `device_risk` et `behavior_profiles` à chaque run — l'API
lit Mongo, jamais la mémoire du worker.

Réglages : `ANALYTICS_ENABLED` (défaut true), `ANOMALY_ML_MODELS_DIR`
(défaut vide = règles seules).

## 7. Démo & évaluation

```bash
uvicorn app.demo.main:app --port 8100    # http://localhost:8100
```
La démo V2 auto-entraîne un Isolation Forest au démarrage (si sklearn
installé) et montre : trajectoires, **Risk Scores en direct** (barres 0-100 +
composants), **timeline par appareil**, **explications au clic** sur chaque
anomalie, bouton **📊 Métriques** (P/R/F1/FPR sur les 14 scénarios
étiquetés), export **Dataset CSV**. Verdict PASS/FAIL des scénarios : sur les
règles déterministes uniquement (les détections ML sont un bonus, pas le
contrat).

Tests : `python -m pytest tests/` — 59 tests (V1 + V2), sans Mongo/Redis ;
les tests ML sont *skipped* proprement si sklearn absent.

## 8. Fichiers

| Fichier | Rôle |
|---|---|
| `app/services/analytics/*` | Plateforme (voir §1) |
| `app/services/analytics/ml/*` | Modèles + registry + adapter + CLI train |
| `app/models/behavior_profile.py`, `device_risk.py` | Persistance Mongo |
| `app/services/anomaly_bridge.py` → `MongoAnalyticsStore` | Upserts profils/risque |
| `app/workers/anomaly_engine.py` | Worker: pipeline complet + warm-start profils |
| `app/api/dashboard/analytics.py` | Endpoints §6 |
| `tests/test_analytics_*.py` | 28 tests V2 |
