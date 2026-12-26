<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="../custom_components/domoticz_mqtt/brand/dark_logo@2x.png">
    <img src="../custom_components/domoticz_mqtt/brand/logo@2x.png" alt="Domoticz MQTT Bridge" height="110">
  </picture>
</p>

# Domoticz MQTT Bridge (Home Assistant) — V0.1.14

Remplace Domoticz par Home Assistant **sans reprogrammer les firmwares** : l'intégration lit les trames
`domoticz/in`, crée les entités automatiquement et commande les équipements en simulant `domoticz/out`.

## Installation
- **Marketplace (HA 2026.11+)** : Paramètres → Marketplace → *Ajouter depuis un lien* → URL du dépôt, catégorie *Intégration* → Installer.
- **HACS (HA 2026.10 et plus ancien)** : Dépôts personnalisés → URL du dépôt → catégorie *Intégration* → télécharger → redémarrer HA.
- **Manuel** : copier `custom_components/domoticz_mqtt` dans `<config>/custom_components/` → redémarrer HA.
- Paramètres → Appareils et services → Ajouter une intégration → *Domoticz MQTT Bridge* (topics `domoticz/in` / `domoticz/out`).
- Prérequis : l'intégration **MQTT** de Home Assistant doit être configurée sur le même broker.

## Règles de création des entités (nom par défaut `IDX_<idx>_<indice>`)
Les règles sont volontairement simples : **tout est créé en capteur**, avec des indices qui ne changent jamais d'une trame à l'autre. Vous changez ensuite le type (interrupteur, capteur binaire, nombre…) dans **Configurer → Renommer / reconfigurer**. L'import depuis Domoticz garde les types fournis par Domoticz.

| Trame reçue sur `domoticz/in` | Entités créées |
|---|---|
| `nvalue` 0 ou 1, `svalue` vide ou `"0"` | `IDX_10_0` = 0 ou 1 |
| `nvalue` ≥ 2, `svalue` vide | `IDX_10_0` = 2 ou plus |
| `nvalue` 0, `svalue` `"5.5"` | `IDX_10_0` = 5.5 |
| `nvalue` 0, `svalue` `"5.5;17.2;25"` | `IDX_10_0` = 5.5, `IDX_10_1` = 17.2, `IDX_10_2` = 25 |
| `nvalue` ≠ 0 avec un `svalue` (alerte, humidité de Domoticz…) | les valeurs de `svalue` dans `IDX_10_0…`, `nvalue` dans l'indice suivant (ex. texte dans `IDX_10_0`, niveau dans `IDX_10_1`) |
| `switchlight` `On` / `Off` | `IDX_10_0` capteur binaire (1/0) |
| `switchlight` `Toggle` | inverse l'état connu de `IDX_10_0` (ignoré si l'état est inconnu) |
| `switchlight` `Set Level` | `IDX_10_1` capteur (niveau) |
| `setcolbrightnessvalue` | `IDX_10_1` luminosité, `IDX_10_2` couleur (`#RRGGBB` ou `hue 274`) |

Un capteur vu d'abord à 0 puis à 24.6 reste dans `IDX_10_0` : rien n'est jamais déplacé vers un autre indice. Quand `nvalue` repasse à 0, l'entité qui le portait (le niveau d'une alerte, par exemple) repasse aussi à 0.

**Les autres commandes Domoticz n'ont pas d'entité.** Elles sont transmises à Home Assistant sous la forme d'un **événement** nommé `domoticz_mqtt_command`, à utiliser dans les automatisations (Paramètres → Automatisations et scènes → déclencheur *Événement*) :

| Commande | Données de l'événement |
|---|---|
| `switchscene` | `command`, `idx`, `switchcmd` |
| `setuservariable` | `command`, `idx`, `value` |
| `customevent` | `command`, `event`, `data` |
| `sendnotification` | `command`, `subject`, `body`, `name`, `priority`… |
| `addlogmessage` | `command`, `message` |

`getdeviceinfo` et `getsceneinfo` (un appareil qui demande des informations) sont ignorés. Les scènes et les groupes vivent dans Home Assistant : créez-les-y et déclenchez-les depuis l'événement `switchscene` si un appareil l'envoie encore.

## Ajouter manuellement un interrupteur ou un sélecteur
Configurer → **Ajouter un interrupteur / sélecteur** : l'entité existe sans attendre de trame du capteur.
- **Interrupteur** (`switch`) : indice 0 (`IDX_x_0`). État lu sur `On`/`Off` ou `nvalue` 0/1.
- **Interrupteur sélecteur** (`select`) : indice 1 (`IDX_x_1`). Niveaux saisis comme dans Domoticz,
  ex. `Off|Niveau 1|Niveau 2|Niveau 3` = niveaux 0, 10, 20, 30 (2 noms au moins, 100 au plus). Commande publiée :
  `{"idx":435,"nvalue":2,"svalue1":"20"}` (niveau 0 → `nvalue` 0).
- Si l'entité existe déjà (découverte automatiquement), elle est simplement convertie.

## Identifiants d'entités et appareils
L'`entity_id` est toujours basé sur l'IDX : `sensor.idx_12_1`, `switch.idx_16_0`, `select.idx_443_1`...
Il ne change pas quand on renomme l'entité. Les appareils s'appellent `IDX 12` (ou le nom du dispositif Domoticz après un import). Dans le tableau de la page de
l'intégration, chaque appareil affiche les types de ses entités (ex. `sensor`, `sensor, switch`) suivis du nombre d'entités.
Les anciens identifiants générés automatiquement (`sensor.domoticz_idx_12_idx_12_1`) sont migrés au
démarrage ; un identifiant choisi à la main n'est jamais modifié. Vérifiez ensuite vos tableaux de bord et automatisations.

## Importer depuis Domoticz
Ordre recommandé : **importer d'abord depuis Domoticz** s'il est encore disponible (types, noms, unités et actions exacts), puis, si besoin, laisser la découverte MQTT créer les appareils restants. Sans Domoticz, utilisez la découverte MQTT seule. Dans les deux cas, chaque entité reste modifiable à volonté dans Configurer.

### Récupération des entités
Un écran unique, dans l'assistant d'installation puis dans **Configurer → Récupération des entités**, règle :
- **Récupération automatique depuis les trames MQTT (ON/OFF)** : ON = une trame d'un IDX inconnu crée l'entité ;
  OFF = seules les entités existantes (importées, ajoutées ou déjà découvertes) sont mises à jour.
- **Importation depuis Domoticz** : *Aucun import*, *Tout importer* ou *Choisir les dispositifs*
  (URL, utilisateur et mot de passe de l'API HTTP, mémorisés pour les imports suivants).

À l'**installation**, la récupération automatique est sur **OFF** par défaut (et l'import sur *Tout importer*) : l'import
est appliqué au démarrage, **avant** l'abonnement MQTT, donc avant toute trame. Les entités naissent avec nom, unité,
classe d'appareil et classe d'état complets, ce qui évite la réparation HA « l'unité a changé ». Une fois les entités
importées et configurées, passer la récupération automatique sur ON (Configurer) pour découvrir les autres capteurs.

| Récupération auto | Import Domoticz | Résultat |
|---|---|---|
| OFF | Tout / Sélection | recommandé à l'installation : seules les entités importées existent |
| ON | Tout / Sélection | import puis découverte des nouveaux IDX |
| ON | Aucun | comportement historique : entités créées à la première trame |
| OFF | Aucun | aucune entité créée : un **avertissement** (sans blocage) permet de continuer, par exemple avant un import manuel ultérieur ; dans Configurer, il n'apparaît que s'il n'existe aucune entité |

Valeur par défaut d'une intégration déjà installée avant la V1.8 : récupération automatique sur ON (inchangée).

⚠️ Prérequis Domoticz : si un identifiant est exigé, cochez dans Domoticz *Configuration → Paramètres → Sécurité → Protection API → « Autoriser l'authentification Basic-Auth en HTTP (API seulement) »*, sinon la connexion est refusée (inutile si l'adresse de HA est dans les réseaux locaux de Domoticz sans identifiant, ou avec une adresse `https://`). L'URL, l'utilisateur et le mot de passe sont mémorisés dans la configuration de l'intégration (en clair dans `.storage`, comme tous les identifiants de HA).

### Dispositifs importés
| Dispositif Domoticz | Entités créées |
|---|---|
| Interrupteur On/Off, sonnette, boutons | `IDX_x_0` switch |
| Sélecteur (LevelNames) | `IDX_x_1` select avec les niveaux |
| Variateur | `IDX_x_0` switch + `IDX_x_1` number |
| Contact, mouvement, fumée... | `IDX_x_0` binary_sensor (lecture seule) |
| Temp / Temp + Humidity / Temp + Humidity + Baro | `IDX_x_0`... `IDX_x_4` avec unités et classes |
| Humidité | `IDX_x_0` (état) + `IDX_x_1` (humidité) |
| Alerte | `IDX_x_0` (texte) + `IDX_x_1` (niveau) |
| Autres capteurs | `IDX_x_0` avec l'unité lue dans *Data* |
Aucun dispositif n'est présélectionné. Le nom Domoticz devient le nom de l'**appareil** HA (ex. « Bandeau Cuisine Blanc »
au lieu de « IDX 48 ») et celui des entités ; un nom d'appareil donné à la main dans HA reste prioritaire. Les entités déjà présentes sont conservées, sauf si l'option de
remplacement est cochée. Un capteur multi-valeurs hors liste n'obtient que l'indice 0 ; les autres indices sont créés
à la première trame reçue (nom `IDX_x_n`).

## Actions HTTP et description (reprises de Domoticz)
Domoticz peut associer des **actions** à un dispositif : une URL appelée à l'allumage / à l'extinction d'un interrupteur
(*Action On / Action Off*), ou une URL par niveau d'un sélecteur (*Actions des niveaux*, sans limite de nombre :
17 niveaux et plus sont acceptés). L'import les reprend et HA les exécute :
- **Interrupteur** : l'action *On* ou *Off* est appelée à chaque commande venant de HA.
- **Sélecteur** : l'action du niveau choisi est appelée (ligne n = niveau n, dans l'ordre des noms).
- Appel HTTP GET, délai de 10 s, adresse envoyée telle quelle (`%20`, `%3B`... conservés). Un échec lève une erreur
  visible dans HA ; mots de passe et jetons sont masqués dans les messages et les journaux.
- Les actions ne sont **jamais** appelées à la réception d'une trame MQTT (pas de boucle ni de doublon).
- Seules les adresses `http://` et `https://` sont reprises : une action `script://` s'exécute sur la machine de
  Domoticz ; elle est comptée « non reprise » dans le message de fin d'import.
- Un dispositif sur matériel *Dummy* (interrupteur virtuel) avec actions n'est plus publié sur `domoticz/out`
  (case **Publier aussi la commande sur domoticz/out**, réglable par entité).

Configurer → **Renommer / reconfigurer une entité** permet de voir, ajouter ou corriger les URL : *On* / *Off* pour un
interrupteur, une URL par ligne pour un sélecteur (ligne vide = aucune action). Ces champs sont visibles par un
administrateur ; les URL sont mémorisées dans `.storage` en clair, comme tous les identifiants de HA, et ne sont jamais
exposées dans les attributs de l'entité.

Le champ **Description** de Domoticz (IP, MAC, notes...) est repris dans l'attribut `description` des entités du dispositif
et reste modifiable dans le même formulaire.

## Renommer / commander
Paramètres → Appareils et services → Domoticz MQTT Bridge → **Configurer** :
- *Renommer / reconfigurer* : nom, type, unité, classe d'appareil. Pour un appareil à une seule entité, le nouveau nom
  est aussi celui de l'appareil dans le tableau ; avec plusieurs entités, un champ *Nom de l'appareil* est proposé.
  Choisir le type **Interrupteur** (switch) ou **Niveau** (number) rend l'entité commandable.
- Trames publiées sur `domoticz/out` :
  - switch : `{"idx":106,"nvalue":1}` / `{"idx":106,"nvalue":0}`
  - number : `{"idx":435,"nvalue":2,"svalue1":"20"}` (niveau 0 → `nvalue` 0)
- Service `domoticz_mqtt.send_command` (idx, nvalue, svalue1) pour toute autre trame.

## Tests
`python -m unittest discover tests` (analyseur de trames, sans Home Assistant).

## Images
L'icône et le logo (`../custom_components/domoticz_mqtt/brand/`) sont affichés par HA 2026.3 et suivants ; ils sont
regénérés avec `python tools/generer_images.py` (Pillow).

## Courbe d'historique identique à un capteur Tasmota
Un capteur Tasmota est déclaré à HA avec une **unité**, une **classe d'appareil**, une **classe d'état** et
**force_update** (un enregistrement à chaque mesure, même identique). Sans ces réglages, HA trace des barres, ou des
points manquants. Les mêmes réglages sont disponibles ici (Configurer) :
- **Courbe : unité, classe d'appareil, classe d'état** : choisir plusieurs capteurs puis un *type de mesure*
  (Température : °C + `temperature` + mesure ; Humidité, Pression, Puissance, Énergie, Tension, Courant, Éclairement),
  ou régler unité / classe d'appareil / classe d'état champ par champ (un champ vide n'est pas modifié).
- **Renommer / reconfigurer une entité** : mêmes champs pour une entité, plus *Forcer la mise à jour*.

Par défaut : `force_update` est actif (comme Tasmota) ; la classe d'état est automatique (mesure dès qu'une unité ou
une classe est définie, total croissant pour énergie, gaz, eau) ; la classe d'appareil est déduite d'une unité sans
ambiguïté (°C -> temperature, hPa -> pressure, W -> power, kWh -> energy, V, A, lx, Hz ; pas le « % »).
Une classe d'appareil sans unité reçoit l'unité usuelle (temperature -> °C...).
Les statistiques (courbe agrégée sur 5 minutes, bande min-max) ne démarrent qu'à partir du moment où la classe d'état
est active : l'historique antérieur n'est pas recalculé. Si HA signale un changement d'unité, utiliser
Outils de développement -> Statistiques pour corriger.
Une unité définie rend une valeur texte « inconnue » : réservé aux valeurs numériques.

## Supprimer des entités
Configurer → **Supprimer des entités** : choisir certaines entités, ou cocher **Supprimer toutes les entités**
(l'option l'emporte sur la sélection). Aucune entité n'est présélectionnée. Une entité supprimée est recréée dès la
réception d'une trame valide, avec le nom, le type et les réglages par défaut (les noms, unités et types
personnalisés, ainsi que les interrupteurs et sélecteurs ajoutés ou importés, sont donc à refaire).

## Import avec remplacement : l'unité est protégée
Avec « Remplacer les entités déjà existantes », le nom et le type sont remplacés, mais l'unité (et la classe d'appareil)
d'une entité qui a déjà une unité ne change jamais : HA réclamerait sinon une réparation « l'unité a changé » si des
statistiques existent. Le message de fin indique combien d'unités ont été conservées. Limite : une entité sans unité qui
aurait déjà des statistiques à unité vide reçoit l'unité de l'import, ce qui peut déclencher cette réparation.
