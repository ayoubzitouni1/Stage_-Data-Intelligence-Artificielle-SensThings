# T3-Shield — Plan de démonstration live devant le jury (3 à 5 min)

Contrairement à la vidéo (montre le système global en 2 minutes), cette démonstration live **approfondit une seule fonctionnalité** : le parcours complet d'une télémétrie jusqu'à une alerte expliquée, avec **le fil visible en une seule fois** — la salle de démonstration entière tourne pendant que le jury regarde.

Fonctionnalité choisie : **le rejeu complet des 14 scénarios** (« ▶ Run Demo »), plus riche que dans la vidéo car ici on peut prendre le temps de commenter chaque étape sans contrainte de montage.

## Pourquoi ce choix

- C'est la fonctionnalité la plus stable du projet (testée à plusieurs reprises aujourd'hui, résultat identique à chaque exécution grâce à la graine aléatoire fixée dans le code — `random.seed(42)`).
- Elle ne dépend d'aucune saisie manuelle risquée pendant la présentation — un seul clic déclenche tout.
- Elle montre en une seule fois : les 13 règles, le score de risque, l'explicabilité, et le contrôle qualité (scénarios PASS/FAIL) — soit l'essentiel du travail réalisé.

## Prérequis (à faire avant que le jury n'entre dans la salle)

1. Backend démarré (voir commandes exactes dans `DEMO_ANALYSIS.md` ou ci-dessous).
2. Données nettoyées (`seed_demo --wipe-data`).
3. Navigateur ouvert sur `http://127.0.0.1:8100`, page chargée (modèle ML déjà entraîné — le badge doit afficher `ML: isolation_forest`, pas `ML: —`).
4. Cliquer une fois sur « Réinitialiser » juste avant que le jury ne s'installe, pour repartir d'un état propre.

## Déroulé (4 minutes)

### 1. Introduction du serveur (30 s)

Montrer l'écran d'accueil sans rien cliquer.

> « Ceci est un serveur de démonstration autonome — il ne dépend d'aucune base de données, tout tourne en mémoire. Vous voyez le plan d'une salle d'examen : la zone verte est autorisée, la zone rouge est interdite. Le catalogue en bas liste les treize règles de détection réellement implémentées. Quatorze scénarios sont disponibles, chacun rejouant un comportement réel d'appareil. »

### 2. Lancement et lecture en direct (90 s)

Cliquer sur **« ▶ Run Demo »**.

> « Je lance les quatorze scénarios d'un coup. Regardez le plan : chaque trajectoire correspond à un appareil différent. »

Pendant que ça tourne (quatorze scénarios s'enchaînent, environ 15 à 25 secondes), commenter en direct ce qui apparaît :
- Pointer le compteur d'anomalies qui monte (LOW/MEDIUM/HIGH/CRITICAL).
- Pointer la trajectoire qui entre dans la zone rouge (« voilà l'entrée en zone interdite, la plus grave »).
- Pointer la liste des scores de risque qui se remplit et se trie.

### 3. Décomposition du risque (45 s)

Une fois le rejeu terminé, cliquer sur la barre de risque la plus haute (device `FORBID`, score 100).

> « Ce score de 100 n'est pas une boîte noire. Il combine trois composantes : le poids des règles déclenchées, la contribution du modèle de machine learning, et l'écart au comportement habituel de l'appareil — chacune plafonnée pour qu'aucune ne domine les autres. »

*(Si l'interface affiche la décomposition au survol de la barre, la montrer explicitement ; sinon, se référer à l'explication de l'anomalie associée dans le panneau de droite.)*

### 4. Explicabilité (45 s)

Cliquer sur une carte d'anomalie comportementale (`UNUSUAL_BEHAVIOR`, appareil `BEHAVIOR`) pour la déplier.

> « Voici l'explication détaillée. Cet appareil a une vitesse habituelle de 0,44 mètre par seconde. Le système a mesuré 2,57 — un écart type supérieur à 20 fois sa variation normale. C'est ce qui déclenche l'alerte, et c'est exactement ce message qui est affiché au superviseur. »

### 5. Preuve de non-régression — le panneau Métriques (30 s)

Cliquer sur **« 📊 Métriques »**.

> « Enfin, chaque scénario est étiqueté : je sais exactement quelles règles il doit déclencher. Ce tableau compare ce qui était attendu à ce qui a été détecté, règle par règle. Si je casse un seuil de détection en modifiant le code, ce tableau me le dit immédiatement, avant que ça n'atteigne la production. »

### 6. Clôture (20 s)

> « Cette même architecture — le moteur, le score de risque, l'explicabilité — est celle qui tourne dans le backend de production, branchée à MongoDB, Redis et à un vrai worker périodique. Ce que vous venez de voir sur ce serveur autonome est la logique exacte, pas une simulation séparée. »

## Questions probables et réponses courtes

- **« Ces scénarios sont-ils aléatoires à chaque fois ? »** — Non, la graine est fixée dans le code (`random.seed(42)`), donc le résultat est reproductible. C'est volontaire pour la démonstration et pour les tests automatisés.
- **« Le score de risque diminue-t-il avec le temps ? »** — Oui, chaque anomalie perd la moitié de son poids toutes les 10 minutes ; ça ne sera pas visible dans une démonstration de quelques minutes, mais c'est vérifiable dans le code (`app/services/analytics/risk.py`) et documenté dans le rapport.
- **« Est-ce que ça fonctionne avec de vraies positions GPS ? »** — Pas encore : le firmware du dispositif T3 Shield n'envoie pas encore de position continue. Les positions utilisées ici sont simulées ; les règles spatiales sont écrites et testées, prêtes à s'activer dès que la donnée réelle arrivera.
