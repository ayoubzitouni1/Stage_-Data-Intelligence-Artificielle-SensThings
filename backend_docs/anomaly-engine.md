# Moteur de détection d'anomalies — Documentation technique

**Équipe :** AI & Data · **Statut :** v1 (règles) — prêt pour l'ajout de modèles ML

Le moteur détecte automatiquement les situations anormales à partir de la
télémétrie des appareils IoT : appareil hors ligne, perte de signal,
immobilité anormale, vitesse/déplacement anormal, sortie de zone, entrée en
zone interdite, incohérences de données, données manquantes, comportement
inhabituel par rapport aux habitudes de l'appareil.

---

## 1. Architecture

```
                          ┌─────────────────────────────────────────────┐
                          │  CŒUR PUR — app/services/anomaly/           │
                          │  (zéro import Mongo/Redis/app.config)       │
  TelemetryEvent ───────► │                                             │
                          │  state.py    fenêtres glissantes / device   │
                          │  rules/      13 règles (5 familles)         │
                          │  detectors   hook ML (BaseMLDetector)       │
                          │  engine.py   orchestrateur + cooldowns      │
                          └───────────────┬─────────────────────────────┘
                                          │ AnomalyEvent
              ┌───────────────────────────┼───────────────────────────┐
              ▼                           ▼                           ▼
   InMemoryAnomalyRepository   MongoAnomalyRepository        publish_anomaly()
   (démo, tests, sans DB)      (anomaly_bridge.py)           (Redis → WebSocket
                                collection `anomalies`        type "device.anomaly")
```

**Principe clé — inversion de dépendance :** le cœur ne connaît ni MongoDB ni
Redis. Deux *protocols* (`AnomalyRepository`, `TelemetrySource` dans
`app/services/anomaly/repository.py`) définissent le contrat de stockage ;
les implémentations mémoire (démo/tests) et Mongo (`anomaly_bridge.py`) sont
interchangeables. C'est ce qui permet de développer et tester **sans accès à
la base de données**.

### Fichiers

| Fichier | Rôle |
|---|---|
| `app/services/anomaly/events.py` | Schémas : `TelemetryEvent` (entrée), `AnomalyEvent` (sortie), `ZoneDef`, `Severity` |
| `app/services/anomaly/config.py` | `AnomalyEngineConfig` — tous les seuils, documentés |
| `app/services/anomaly/state.py` | État par appareil (fenêtres glissantes, métriques dérivées, flags, cooldowns) |
| `app/services/anomaly/geometry.py` | Distance, vitesse, cap, point-dans-polygone |
| `app/services/anomaly/rules/` | 1 module par famille de règles |
| `app/services/anomaly/engine.py` | `AnomalyEngine` : `process_event()` + `sweep()` |
| `app/services/anomaly/detectors.py` | `BaseMLDetector` — point d'entrée des futurs modèles ML |
| `app/services/anomaly/repository.py` | Protocols + implémentations **en mémoire** |
| `app/services/anomaly_bridge.py` | Implémentations **MongoDB** des protocols (seul fichier qui touche Beanie) |
| `app/models/anomaly.py`, `app/models/zone.py` | Documents Beanie (collections `anomalies`, `zones`) |
| `app/workers/anomaly_engine.py` | Worker périodique (curseur durable `WorkerState`, pattern notifications) |
| `app/api/dashboard/anomalies.py` | Endpoints dashboard |
| `app/demo/` | Démo standalone sans DB (serveur + UI + scénarios) |
| `tests/test_anomaly_*.py` | 31 tests unitaires + test d'acceptation des scénarios |

---

## 2. Catalogue des règles

| rule_id | Famille | Sévérité | Déclencheur | Données requises |
|---|---|---|---|---|
| `DEVICE_OFFLINE` | connectivity | high | Aucune télémétrie depuis 360 s (sweep) | heartbeats ✅ |
| `SIGNAL_LOSS` | connectivity | medium | Trou > 180 s entre 2 événements puis reprise | heartbeats ✅ |
| `MISSING_DATA` | connectivity | low | Champs attendus absents (batterie, position…) | heartbeats ✅ |
| `ABNORMAL_IMMOBILITY` | movement | medium | Aucun mouvement depuis 15 min (position OU flag `mobile`) | heartbeats ✅ / position ⏳ |
| `ABNORMAL_SPEED` | movement | high | Vitesse > 3 m/s | position ⏳ |
| `POSITION_JUMP` | data_quality | medium | Vitesse > 10 m/s (téléportation = donnée corrompue) | position ⏳ |
| `SHARP_TURN` | movement | low | Virage > 100° à vitesse > 0,5 m/s | position ⏳ |
| `ZONE_EXIT` | zone | high | Position hors de toute zone autorisée | position ⏳ + zones |
| `FORBIDDEN_ZONE` | zone | critical | Position dans une zone interdite | position ⏳ + zones |
| `SENSOR_FAULT` | data_quality | medium | Statuts device/app/SDR anormaux, surchauffe > 80 °C | heartbeats ✅ |
| `DATA_INCONSISTENCY` | data_quality | medium | Timestamp futur, événements désordonnés, batterie qui remonte | heartbeats ✅ |
| `LOW_BATTERY` | data_quality | low | Batterie < 15 % | heartbeats ✅ |
| `UNUSUAL_BEHAVIOR` | behavior | medium | Vitesse à z-score > 3 vs baseline de CET appareil | position ⏳ |

✅ = fonctionne dès aujourd'hui avec les heartbeats existants.
⏳ = dormant tant que le firmware n'envoie pas la position continue
(`TelemetryEvent.position`) — s'active automatiquement dès que la donnée arrive.

**Anti-spam :** cooldown par (appareil, règle) — 120 s par défaut,
`LOW_BATTERY` 900 s. Les règles à période (`DEVICE_OFFLINE`,
`ABNORMAL_IMMOBILITY`) n'émettent qu'**une fois par épisode** (flag réarmé au
retour du signal / au mouvement).

---

## 3. Configuration

Tous les seuils sont dans `AnomalyEngineConfig` (`app/services/anomaly/config.py`) —
voir les descriptions de champs. Réglages worker dans `app/config.py` :

| Variable d'env | Défaut | Rôle |
|---|---|---|
| `ANOMALY_ENGINE_ENABLED` | `true` | Active/désactive la boucle du worker |
| `ANOMALY_ENGINE_INTERVAL_SECONDS` | `30` | Période d'exécution |
| `ANOMALY_BATCH_SIZE` | `500` | Heartbeats max par itération (borne mémoire) |

---

## 4. Démo sans base de données

```bash
uvicorn app.demo.main:app --port 8100
# puis ouvrir http://localhost:8100
```

L'interface permet de :
- lancer **Run Demo** : 14 scénarios (1 normal + 13 anormaux) joués en séquence,
  avec verdict PASS/FAIL par scénario (règles attendues vs détectées) ;
- lancer chaque scénario individuellement ;
- visualiser la salle, les zones, les trajectoires simulées, le flux
  d'anomalies (sévérité, règle, message) **en temps réel** (WebSocket) ;
- injecter un événement custom : `POST /api/event` avec un JSON `TelemetryEvent`.

Les horodatages des scénarios sont **simulés** (une immobilité de 17 min se
rejoue en quelques secondes) — le moteur évalue sur le temps des événements,
pas sur l'horloge murale, ce qui rend tout reproductible.

## 5. Tests

```bash
python -m pytest tests/ -q       # 31 tests, aucun besoin de Mongo/Redis
```

`tests/test_anomaly_scenarios.py` est le **test d'acceptation** : chaque
scénario de démo doit déclencher *exactement* ses règles attendues. Toute
modification de seuil/règle qui casse un contrat de scénario fait échouer ce
test avant d'atteindre la démo ou la prod.

---

## 6. Brancher la vraie base MongoDB (guide de migration)

Le code est **déjà branché** — il n'y a rien à réécrire, seulement à déployer :

1. **Rien à faire dans le cœur.** Le worker (`app/workers/anomaly_engine.py`)
   utilise déjà `MongoTelemetrySource` + `MongoAnomalyRepository`
   (`app/services/anomaly_bridge.py`). La démo et les tests utilisent les
   implémentations mémoire. Les deux respectent les mêmes protocols.
2. **Collections & index :** `Anomaly` et `Zone` sont enregistrés dans
   `app/models/__init__.py` → Beanie crée les collections et index au
   démarrage des pods (aucune migration manuelle). Un index `created_at` a
   été ajouté à `device_heartbeats` pour le scan par curseur du worker.
3. **Curseur :** au premier démarrage, le worker part de `now` (jamais de
   replay de l'historique — même durcissement que le worker notifications).
4. **Zones :** insérer des documents `zones` (polygones en mètres,
   `kind: authorized|forbidden`) pour activer les règles de zone. Sans zones,
   ces règles restent silencieuses (opt-in par déploiement).
5. **Live :** les anomalies partent sur le canal Redis `devices:{client_id}`
   avec `type: "device.anomaly"` — le handler WebSocket existant les fan-out
   sans modification. Le frontend filtre sur `type`.
6. **API :** `GET /api/v1/anomalies` (filtres : severity, status, category,
   device_id, org_unit_id, dates, pagination), `GET /api/v1/anomalies/rules`
   (catalogue), `PATCH /api/v1/anomalies/{id}` (open → acknowledged/resolved,
   audité). Permission : `can_view_devices`; clamp org_unit appliqué.
7. **Rollback :** `ANOMALY_ENGINE_ENABLED=false` coupe le worker sans
   redéploiement de code.

### Quand le firmware enverra la position

Étendre le mapping `heartbeat_to_event()` dans `anomaly_bridge.py` (ou mapper
une nouvelle collection de positions dans `fetch_events()`) pour remplir
`TelemetryEvent.position` — les 6 règles dormantes (vitesse, saut, virage,
zones, comportement) s'activent automatiquement, sans autre changement.

---

## 7. Ajouter un modèle ML (roadmap)

Un détecteur ML **est une règle** (`app/services/anomaly/detectors.py`) :

```python
class IsolationForestDetector(BaseMLDetector):
    rule_id = "ML_ISOLATION_FOREST"
    threshold = 0.65
    def __init__(self, model_path):
        self._model = joblib.load(model_path)
    def score(self, state, event, metrics):
        return float(-self._model.score_samples([[metrics.speed_mps or 0, ...]])[0])

engine.register_rule(IsolationForestDetector("models/iforest.joblib"))
```

Cooldowns, persistance, publication WebSocket, API et démo fonctionnent sans
modification. La baseline statistique z-score (`UNUSUAL_BEHAVIOR`) illustre le
pattern en pur Python.
