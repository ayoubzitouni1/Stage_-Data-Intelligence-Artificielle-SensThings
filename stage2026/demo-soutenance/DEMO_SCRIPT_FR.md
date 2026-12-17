# T3-Shield — Script oral de la vidéo de démonstration (2 minutes)

À lire pendant l'enregistrement de l'écran, ou à mémoriser pour le doublage. Chaque bloc correspond exactement à une scène de `DEMO_STORYBOARD.md`. Le texte est calibré pour un débit oral normal (~2,3 mots/seconde) — ne pas accélérer, quitte à couper une phrase secondaire plutôt que de parler trop vite.

---

### [0:00 – 0:08] SCÈNE 1 — Introduction

**Ce qui est affiché :** diapositive de titre (T3-Shield, SensThings, EMSI).

**Ce que je dis :**
> « T3-Shield : une plateforme intelligente de détection et d'analyse des anomalies pour la surveillance des examens. »

*(silence, transition vers le navigateur)*

---

### [0:08 – 0:23] SCÈNE 2 — Vue globale du système

**Ce qui est affiché :** tableau de bord superviseur, connecté, KPIs en haut.

**Ce que je dis :**
> « Voici le tableau de bord d'un superviseur régional. En un coup d'œil : le nombre d'analyses effectuées, l'état du parc d'appareils, et le risque maximal détecté en ce moment. »

---

### [0:23 – 0:38] SCÈNE 3 — Données IoT

**Ce qui est affiché :** tableau des appareils, zoom sur une ligne.

**Ce que je dis :**
> « Chaque dispositif T3 Shield remonte en continu sa télémétrie : batterie, température, statut des capteurs. C'est cette donnée brute que le système va maintenant interpréter. »

---

### [0:38 – 1:03] SCÈNE 4 — Détection d'une anomalie

**Ce qui est affiché :** serveur de démonstration, plan de la salle, clic sur « Entrée en zone interdite » puis « Comportement inhabituel ».

**Ce que je dis :**
> « Sur mon serveur de démonstration, je rejoue deux situations réelles. Un appareil sort de la zone autorisée et entre dans une zone interdite : le moteur le détecte instantanément et déclenche une alerte critique. Un second appareil accélère brusquement au-delà de son comportement habituel. »

---

### [1:03 – 1:23] SCÈNE 5 — Analyse comportementale

**Ce qui est affiché :** chronologie de l'appareil `SIM-FORBID` (menu déroulant), puis liste des risques.

**Ce que je dis :**
> « Le système garde en mémoire l'historique de chaque appareil : sa télémétrie, les anomalies détectées, et l'évolution de son niveau de risque dans le temps. C'est cette mémoire qui permet de distinguer un événement isolé d'un comportement réellement anormal. »

---

### [1:23 – 1:38] SCÈNE 6 — Risk Score

**Ce qui est affiché :** liste des scores de risque, zoom sur la barre à 100, critique.

**Ce que je dis :**
> « Chaque appareil reçoit un score de risque de 0 à 100. Ici, l'appareil entré en zone interdite atteint 100, niveau critique. Ce score combine les règles déclenchées, l'apprentissage automatique et l'écart au comportement habituel de l'appareil. »

---

### [1:38 – 1:53] SCÈNE 7 — Explicabilité

**Ce qui est affiché :** carte d'anomalie « Comportement inhabituel » dépliée.

**Ce que je dis :**
> « Et surtout, chaque alerte s'explique. Ici : une vitesse de 2,57 mètres par seconde, alors que cet appareil se déplace habituellement à 0,44. Le système ne dit pas seulement qu'il y a une anomalie — il dit pourquoi. »

---

### [1:53 – 2:00] SCÈNE 8 — Conclusion visuelle

**Ce qui est affiché :** retour au tableau de bord ou diapositive de fin.

**Ce que je dis :**
> « T3-Shield : de la donnée brute à une information exploitable. »

---

## Notes de diction

- Ralentir volontairement sur les chiffres (« cent », « zéro virgule quarante-quatre », « deux virgule cinquante-sept ») — c'est ce que le jury retient.
- Ne jamais dire « SHAP », « LIME », « jumeau numérique », ou « quatre modèles actifs » — voir `DEMO_ANALYSIS.md` §1.3.
- Si le score exact affiché diffère légèrement du script lors du tournage (ex. 99 au lieu de 100), s'adapter à l'écran réel plutôt que de forcer le chiffre écrit ici.
