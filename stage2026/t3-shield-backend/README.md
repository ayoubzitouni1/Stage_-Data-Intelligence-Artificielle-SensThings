# T3-Shield — Couche d'intelligence IA (contribution de stage)

Ce dossier contient **uniquement le code que j'ai développé** pendant mon stage Data & IA chez SensThings, sur la branche `ai/v3-intelligence` du backend T3-Shield.
Le reste du backend (code existant de l'entreprise) n'est pas inclus, donc ce dossier ne s'exécute pas seul.

## Contenu
- `app/services/anomaly/` : moteur de détection d'anomalies (règles : zones, mouvement, connectivité, qualité des données, comportement)
- `app/services/localization/` : fusion de capteurs, filtre de Kalman, trajectoires, simulateur
- `app/services/analytics/` : pipeline analytique, profils, score de risque, ML (dont un autoencodeur LSTM en NumPy pur), explicabilité (permutation/SHAP/LIME), corrélation, heatmaps, jumeau numérique, MLOps (drift, registre, ré-entraînement)
- `app/api/dashboard/` : routes API des modules IA
- `app/models/`, `app/schemas/` : modèles Mongo et schémas ajoutés
- `app/workers/`, `app/services/*_bridge.py`, `app/services/pubsub_v3.py` : intégration temps réel
- `app/demo/`, `app/simulator_v3/` : démo autonome et générateur de charge
- `tests/` : tests unitaires et scénarios de bout en bout
- `backend_docs/` : documentation d'architecture et des modules
