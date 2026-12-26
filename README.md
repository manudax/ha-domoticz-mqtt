<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/manudax/ha-domoticz-mqtt/main/custom_components/domoticz_mqtt/brand/dark_logo@2x.png">
    <img src="https://raw.githubusercontent.com/manudax/ha-domoticz-mqtt/main/custom_components/domoticz_mqtt/brand/logo@2x.png" alt="Domoticz MQTT Bridge" height="110">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/manudax/ha-domoticz-mqtt/releases"><img src="https://img.shields.io/github/v/release/manudax/ha-domoticz-mqtt" alt="Latest release"></a>
  <a href="https://github.com/manudax/ha-domoticz-mqtt/actions/workflows/validate.yml"><img src="https://github.com/manudax/ha-domoticz-mqtt/actions/workflows/validate.yml/badge.svg" alt="Validate"></a>
  <a href="https://github.com/manudax/ha-domoticz-mqtt/blob/main/LICENSE"><img src="https://img.shields.io/github/license/manudax/ha-domoticz-mqtt" alt="License"></a>
</p>

<p align="center"><a href="#english">🇬🇧 English</a> &nbsp;·&nbsp; <a href="#francais">🇫🇷 Français</a></p>

---

<a name="english"></a>
## 🇬🇧 English

**Domoticz MQTT Bridge** lets Home Assistant take over from Domoticz **without reprogramming your sensor firmware**. It listens to the MQTT frames your devices already send to Domoticz (`domoticz/in`), creates the matching Home Assistant entities, and sends the commands your actuators already understand (`domoticz/out`). It can also import your devices straight from Domoticz: names, units, selector levels and HTTP actions.

> Independent project, not affiliated with or endorsed by the Domoticz or Home Assistant projects.

### Prerequisites

| Requirement | Details |
|---|---|
| Home Assistant | 2025.1.0 or newer (developed and used on 2026.12) |
| MQTT | the Home Assistant **MQTT** integration, connected to the broker your devices use |
| Your devices | publish Domoticz-format JSON frames on `domoticz/in`, e.g. `{"idx":10,"nvalue":0,"svalue":"21.5"}` or `{"idx":16,"command":"switchlight","switchcmd":"On"}`; actuators listen to `domoticz/out` |
| Domoticz *(optional)* | only to import your devices: its HTTP API must be reachable from Home Assistant (format checked against Domoticz 2026.4), with user and password if Domoticz requires them. ⚠️ **If a login is required, tick *Setup → Settings → Security → API protection → "Allow Basic-Auth authentication over plain HTTP (API only)"* in Domoticz, otherwise the connection is refused** |
| Marketplace or HACS *(optional)* | the Marketplace (built into Home Assistant 2026.11+) or HACS (older versions) for installation and updates |

### Main features

- **Entities from MQTT frames**: every `idx` seen on `domoticz/in` becomes entities named `IDX_<idx>_<index>`, with an entity ID built on the IDX (`sensor.idx_12_0`) so it stays stable when you rename things. Simple rules: everything is created as a *sensor* with indexes that never change, and you pick the final type afterwards in **Configure**. The values of `svalue` go to indexes `0…n`; `nvalue` alone goes to index `0`.
- **Commands on `domoticz/out`**: switches, selector switches (any number of levels) and levels are sent in the JSON format Domoticz uses, e.g. `{"idx":435,"nvalue":2,"svalue1":"20"}`.
- **Import from Domoticz**: all devices or a selection. Names, units, device and state classes, selectors with their level names, initial states, descriptions, and the **HTTP actions** (On/Off and one per selector level) that Home Assistant then runs when you command the entity.
- **Entity retrieval modes**: automatic creation from frames (ON/OFF, OFF by default at installation) and/or import from Domoticz. The import is applied before the first frame, so entities are born complete.
- **Everything configurable from the UI**: add a switch or selector by hand, rename, change type, unit, device class, state class, *force update*, edit HTTP actions, delete some or all entities (they come back when a valid frame arrives if automatic retrieval is ON).
- **Proper history graphs**: one-step presets (temperature, humidity, pressure, power, energy, voltage, current, illuminance) set unit, device class and state class for graphs identical to native sensors.
- **Service** `domoticz_mqtt.send_command`: send any raw `{"idx":…,"nvalue":…,"svalue1":…}` frame.
- **English and French interface**, icon and logo included.

### Installation

**Home Assistant 2026.11 or newer — Marketplace (recommended)**

1. Open **Settings → Marketplace**, accept the risk notice the first time.
2. Select **Add from link**, enter `https://github.com/manudax/ha-domoticz-mqtt` and choose the category **Integration**. (The Marketplace may ask you to connect a GitHub account for custom repositories.)
3. Find **Domoticz MQTT Bridge** in the list, select **Install**, and follow the setup that opens.

**Home Assistant 2026.10 or older — HACS**

1. Open **HACS** → **⋮** (top right) → **Custom repositories**.
2. Repository: `https://github.com/manudax/ha-domoticz-mqtt`, type **Integration**, then **Add**.
3. Search for **Domoticz MQTT Bridge**, click **Download**, then restart Home Assistant.

The button below opens the repository in the Marketplace, or in HACS on older versions:

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=manudax&repository=ha-domoticz-mqtt&category=integration)

**Manually**: download the latest release, copy the folder `custom_components/domoticz_mqtt` into `<config>/custom_components/`, then restart Home Assistant.

### Which way to get your entities? (recommended order)

**A. You still have Domoticz → import first (recommended).** Domoticz knows the exact type, name, unit and actions of every device, so nothing has to be guessed.

1. **Settings → Devices & services → Add integration → Domoticz MQTT Bridge.**
2. Keep the topics `domoticz/in` and `domoticz/out`, or enter your own.
3. **Entity retrieval**: keep *automatic retrieval* **OFF** and choose **Import everything** or **Choose devices**. Enter the Domoticz URL (e.g. `http://192.168.1.10:8080`). ⚠️ Domoticz must either accept Home Assistant's address without login (its *Local Networks* setting), or you give a user and password **and** tick *Allow Basic-Auth authentication over plain HTTP (API only)* in Setup → Settings → Security → API protection.
4. Check and adjust your entities in **Configure**. Then, only if needed, switch *automatic retrieval* **ON** (Configure → Entity retrieval) so that MQTT frames create the devices Domoticz did not know.

**B. Domoticz is no longer available → MQTT discovery.** In step 3 choose **No import** and *automatic retrieval* **ON**. Each device is created from its first frame (rules below), as a simple *sensor* that you then turn into a switch, binary sensor, number… in **Configure → Rename / reconfigure** before finalising your system.

In both cases you can modify any entity by hand at any time (name, type, unit, classes, HTTP actions…).

Importing first matters: entities are created with their final name, unit and classes, which avoids Home Assistant's *unit changed* statistics repairs.

### How frames become entities (MQTT discovery)

The rules are deliberately simple: **everything is created as a sensor**, with indexes that never change from one frame to the next. You change the type (switch, binary sensor, number…) afterwards in **Configure → Rename / reconfigure**. Imports from Domoticz keep the types Domoticz provides.

| Frame received on `domoticz/in` | Entities created |
|---|---|
| `nvalue` 0 or 1, `svalue` empty or `"0"` | `IDX_10_0` = 0 or 1 |
| `nvalue` ≥ 2, `svalue` empty | `IDX_10_0` = 2 or more |
| `nvalue` 0, `svalue` `"5.5"` | `IDX_10_0` = 5.5 |
| `nvalue` 0, `svalue` `"5.5;17.2;25"` | `IDX_10_0` = 5.5, `IDX_10_1` = 17.2, `IDX_10_2` = 25 |
| `nvalue` ≠ 0 together with a `svalue` (alert, Domoticz humidity…) | the `svalue` values in `IDX_10_0…`, `nvalue` in the next index (e.g. text in `IDX_10_0`, level in `IDX_10_1`) |
| `switchlight` `On` / `Off` | `IDX_10_0` binary sensor (1/0) |
| `switchlight` `Toggle` | inverts the known state of `IDX_10_0` (ignored if unknown) |
| `switchlight` `Set Level` | `IDX_10_1` sensor (level) |
| `setcolbrightnessvalue` | `IDX_10_1` brightness, `IDX_10_2` colour (`#RRGGBB` or `hue 274`) |

A sensor first seen at 0 and later at 24.6 stays in `IDX_10_0`: nothing is ever moved to another index. When `nvalue` goes back to 0, the entity that carried it (an alert level, for instance) goes back to 0 too.

**Other Domoticz commands have no entity.** They are sent to Home Assistant as an **event** named `domoticz_mqtt_command`, to use in automations (Settings → Automations & scenes → *Event* trigger):

| Command | Event data |
|---|---|
| `switchscene` | `command`, `idx`, `switchcmd` |
| `setuservariable` | `command`, `idx`, `value` |
| `customevent` | `command`, `event`, `data` |
| `sendnotification` | `command`, `subject`, `body`, `name`, `priority`… |
| `addlogmessage` | `command`, `message` |

`getdeviceinfo` and `getsceneinfo` (a device asking for information) are ignored. Scenes and groups live in Home Assistant: create them there and trigger them from the `switchscene` event if a device still sends it.

### Good to know

- HTTP actions run only when you command an entity from Home Assistant, never when a frame is received. Only `http://` and `https://` actions are imported; Domoticz `script://` actions are not.
- Do not command the same device from Domoticz and from Home Assistant at the same time during the migration: an action would run twice.
- The Domoticz URL, user, password and the action URLs are stored in clear text in Home Assistant's `.storage`, like other Home Assistant credentials. They are never exposed in entity attributes or logs.
- Set the unit and classes when the sensor is created. Changing a unit later makes Home Assistant ask for a statistics repair.
- Detailed documentation (French): [docs/documentation_fr.md](docs/documentation_fr.md).

### Troubleshooting: cannot connect to Domoticz

| Message | Check |
|---|---|
| *Credentials rejected* | User and password, and the Domoticz option **Allow Basic-Auth authentication over plain HTTP (API only)** (Setup → Settings → Security → API protection), or use an `https://` address |
| *Unexpected response* | The URL and port (e.g. `http://192.168.1.10:8080`, no path), and the same Basic-Auth option |
| *Cannot reach Domoticz* | Network and firewall between Home Assistant and Domoticz, and the port |

### Support and license

Bug reports and ideas: [GitHub issues](https://github.com/manudax/ha-domoticz-mqtt/issues). See the [LICENSE](LICENSE) file.

---

<a name="francais"></a>
## 🇫🇷 Français

**Domoticz MQTT Bridge** permet à Home Assistant de prendre le relais de Domoticz **sans reprogrammer les firmwares de vos capteurs**. L'intégration écoute les trames MQTT que vos appareils envoient déjà à Domoticz (`domoticz/in`), crée les entités Home Assistant correspondantes et envoie les commandes que vos actionneurs comprennent déjà (`domoticz/out`). Elle peut aussi importer vos dispositifs directement depuis Domoticz : noms, unités, niveaux de sélecteurs et actions HTTP.

> Projet indépendant, sans lien avec les projets Domoticz ou Home Assistant et non approuvé par eux.

### Prérequis

| Prérequis | Détails |
|---|---|
| Home Assistant | 2025.1.0 ou plus récent (développé et utilisé sur la 2026.12) |
| MQTT | l'intégration **MQTT** de Home Assistant, reliée au broker utilisé par vos appareils |
| Vos appareils | publient des trames JSON au format Domoticz sur `domoticz/in`, par exemple `{"idx":10,"nvalue":0,"svalue":"21.5"}` ou `{"idx":16,"command":"switchlight","switchcmd":"On"}` ; les actionneurs écoutent `domoticz/out` |
| Domoticz *(facultatif)* | uniquement pour importer vos dispositifs : son API HTTP doit être joignable depuis Home Assistant (format vérifié avec Domoticz 2026.4), avec utilisateur et mot de passe si Domoticz les exige. ⚠️ **Si un identifiant est exigé, cochez dans Domoticz *Configuration → Paramètres → Sécurité → Protection API → « Autoriser l'authentification Basic-Auth en HTTP (API seulement) »*, sinon la connexion est refusée** |
| Marketplace ou HACS *(facultatif)* | la Marketplace (intégrée à Home Assistant 2026.11+) ou HACS (versions plus anciennes) pour l'installation et les mises à jour |

### Fonctions principales

- **Entités créées depuis les trames MQTT** : chaque `idx` vu sur `domoticz/in` devient des entités nommées `IDX_<idx>_<indice>`, avec un identifiant construit sur l'IDX (`sensor.idx_12_0`), donc stable même si vous renommez. Règles simples : tout est créé en *capteur*, avec des indices qui ne changent jamais, et vous choisissez ensuite le type définitif dans **Configurer**. Les valeurs de `svalue` vont dans les indices `0…n` ; `nvalue` seul va dans l'indice `0`.
- **Commandes sur `domoticz/out`** : interrupteurs, sélecteurs (nombre de niveaux libre) et niveaux sont envoyés au format JSON de Domoticz, par exemple `{"idx":435,"nvalue":2,"svalue1":"20"}`.
- **Import depuis Domoticz** : tous les dispositifs ou une sélection. Noms, unités, classes d'appareil et d'état, sélecteurs avec leurs noms de niveaux, états initiaux, descriptions, et **actions HTTP** (On/Off et une par niveau de sélecteur) que Home Assistant exécute ensuite quand vous commandez l'entité.
- **Modes de récupération des entités** : création automatique depuis les trames (ON/OFF, OFF par défaut à l'installation) et/ou import depuis Domoticz. L'import est appliqué avant la première trame : les entités naissent complètes.
- **Tout se règle dans l'interface** : ajout manuel d'un interrupteur ou d'un sélecteur, renommage, changement de type, d'unité, de classe d'appareil, de classe d'état, *forcer la mise à jour*, édition des actions HTTP, suppression de certaines entités ou de toutes (elles reviennent à la réception d'une trame valide si la récupération automatique est sur ON).
- **Courbes d'historique correctes** : des modèles en une étape (température, humidité, pression, puissance, énergie, tension, courant, éclairement) règlent unité, classe d'appareil et classe d'état pour des courbes identiques à celles des capteurs natifs.
- **Service** `domoticz_mqtt.send_command` : envoie n'importe quelle trame brute `{"idx":…,"nvalue":…,"svalue1":…}`.
- **Interface en français et en anglais**, icône et logo inclus.

### Installation

**Home Assistant 2026.11 ou plus récent — Marketplace (recommandé)**

1. Ouvrez **Paramètres → Marketplace** et acceptez l'avertissement la première fois.
2. Choisissez **Ajouter depuis un lien** (*Add from link*), saisissez `https://github.com/manudax/ha-domoticz-mqtt` et la catégorie **Intégration**. (La Marketplace peut demander de connecter un compte GitHub pour les dépôts personnalisés.)
3. Trouvez **Domoticz MQTT Bridge** dans la liste, cliquez sur **Installer** et suivez la configuration qui s'ouvre.

**Home Assistant 2026.10 ou plus ancien — HACS**

1. Ouvrez **HACS** → **⋮** (en haut à droite) → **Dépôts personnalisés**.
2. Dépôt : `https://github.com/manudax/ha-domoticz-mqtt`, type **Intégration**, puis **Ajouter**.
3. Cherchez **Domoticz MQTT Bridge**, cliquez sur **Télécharger**, puis redémarrez Home Assistant.

Le bouton ci-dessous ouvre le dépôt dans la Marketplace, ou dans HACS sur les versions plus anciennes :

[![Ouvrir ce dépôt dans HACS sur votre Home Assistant.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=manudax&repository=ha-domoticz-mqtt&category=integration)

**Manuellement** : téléchargez la dernière version publiée, copiez le dossier `custom_components/domoticz_mqtt` dans `<config>/custom_components/`, puis redémarrez Home Assistant.

### Comment récupérer vos entités ? (ordre recommandé)

**A. Vous disposez encore de Domoticz → importez d'abord (recommandé).** Domoticz connaît le type exact, le nom, l'unité et les actions de chaque dispositif : rien n'est à deviner.

1. **Paramètres → Appareils et services → Ajouter une intégration → Domoticz MQTT Bridge.**
2. Gardez les topics `domoticz/in` et `domoticz/out`, ou saisissez les vôtres.
3. **Récupération des entités** : laissez la *récupération automatique* sur **OFF** et choisissez **Tout importer** ou **Choisir les dispositifs**. Saisissez l'URL de Domoticz (ex. `http://192.168.1.10:8080`). ⚠️ Domoticz doit soit accepter l'adresse de Home Assistant sans identifiant (son réglage *Réseaux locaux*), soit recevoir un utilisateur et un mot de passe **et** avoir l'option *Autoriser l'authentification Basic-Auth en HTTP (API seulement)* cochée dans Configuration → Paramètres → Sécurité → Protection API.
4. Vérifiez et ajustez vos entités dans **Configurer**. Puis, seulement si besoin, passez la *récupération automatique* sur **ON** (Configurer → Récupération des entités) pour que les trames MQTT créent les appareils que Domoticz ne connaissait pas.

**B. Vous n'avez plus Domoticz → découverte par les trames MQTT.** À l'étape 3, choisissez **Aucun import** et la *récupération automatique* sur **ON**. Chaque appareil est créé dès sa première trame (règles ci-dessous), en simple *capteur* que vous transformez ensuite en interrupteur, capteur binaire, nombre… dans **Configurer → Renommer / reconfigurer**, avant de finaliser votre système.

Dans les deux cas, vous pouvez modifier chaque entité à la main à tout moment (nom, type, unité, classes, actions HTTP…).

Importer d'abord est important : les entités sont créées avec leur nom, leur unité et leurs classes définitifs, ce qui évite les réparations de statistiques « l'unité a changé » de Home Assistant.

### Comment les trames deviennent des entités (découverte MQTT)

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

### Bon à savoir

- Les actions HTTP ne sont exécutées que lorsque vous commandez une entité depuis Home Assistant, jamais à la réception d'une trame. Seules les actions `http://` et `https://` sont importées ; les actions `script://` de Domoticz ne le sont pas.
- Pendant la migration, ne commandez pas le même appareil depuis Domoticz et depuis Home Assistant en même temps : une action serait exécutée deux fois.
- L'URL de Domoticz, l'utilisateur, le mot de passe et les URL d'actions sont enregistrés en clair dans le dossier `.storage` de Home Assistant, comme les autres identifiants de HA. Ils ne sont jamais exposés dans les attributs des entités ni dans les journaux.
- Définissez l'unité et les classes dès la création du capteur. Changer une unité plus tard fait demander une réparation des statistiques par Home Assistant.
- Documentation détaillée (français) : [docs/documentation_fr.md](docs/documentation_fr.md).

### Dépannage : connexion à Domoticz impossible

| Message | À vérifier |
|---|---|
| *Identifiants refusés* | Utilisateur et mot de passe, et l'option Domoticz **Autoriser l'authentification Basic-Auth en HTTP (API seulement)** (Configuration → Paramètres → Sécurité → Protection API), ou utilisez une adresse `https://` |
| *Réponse inattendue* | L'URL et le port (ex. `http://192.168.1.10:8080`, sans chemin), et la même option Basic-Auth |
| *Domoticz injoignable* | Réseau et pare-feu entre Home Assistant et Domoticz, et le port |

### Assistance et licence

Signalement de bogues et idées : [tickets GitHub](https://github.com/manudax/ha-domoticz-mqtt/issues). Voir le fichier [LICENSE](LICENSE).
