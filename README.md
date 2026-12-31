<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/pictures/logo-night.svg">
    <img src=".github/pictures/logo.svg" width="96" alt="">
  </picture>
</p>

<h1 align="center">Rooksaga</h1>

<p align="center"><b>Know why it runs.</b><br>
Rooksaga remembers what runs on your servers, who depends on it and why.<br>
And it says where every fact came from.</p>

<p align="center"><a href="https://demo.rooksaga.com"><b>Demo</b></a> · <a href="install/README.md"><b>Install</b></a> · <a href="https://rooksaga.com">Website</a> · <a href="https://rooksaga.com/posts">Updates</a> · <a href="VISION.md">Vision</a> · <a href="CHANGES.md">What is new</a></p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/pictures/restart-night.webp">
    <img src=".github/pictures/restart.webp" width="640" alt="The page “Can I restart lyra-02?” answers “Not now”. The picture gallery is in use until 23:00, and the next time that fits is tomorrow at 05:00. Below are the 4 services that stop with it, the article that says how to do it, and Mira, who should know.">
  </picture>
</p>

<p align="center"><i>A page of the real app. The observatory in all pictures is invented.</i></p>

## Two short films

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="https://www.youtube.com/watch?v=VJ-DpGB0sZY"><img src=".github/pictures/film-homelab.webp" alt="Watch the film on YouTube. A woman plugs a blue cable into a rack full of cables. Beside her it says: It was just one weekend."></a>
      <p><a href="https://www.youtube.com/watch?v=VJ-DpGB0sZY"><b>It was just one weekend</b></a> (3 minutes)<br>A homelab that grew for three years, and nobody wrote it down.</p>
    </td>
    <td width="50%" valign="top">
      <a href="https://www.youtube.com/watch?v=esAT7Yt8CEc"><img src=".github/pictures/film.webp" alt="Watch the film on YouTube. A baker looks at her phone in a dark bakehouse. Beside her it says: 2:10 a.m. The only expert is asleep."></a>
      <p><a href="https://www.youtube.com/watch?v=esAT7Yt8CEc"><b>The same night, twice</b></a> (2 minutes)<br>A black screen in a bakery, and the only expert is asleep.</p>
    </td>
  </tr>
</table>

<p align="center"><i>The home and the bakery are invented. The pictures and the voice were made with AI, the pages of Rooksaga are real.</i></p>

<p align="center">Follow the project on <a href="https://bsky.app/profile/rooksaga.com">Bluesky</a> and <a href="https://www.youtube.com/@Rooksaga">YouTube</a>.</p>

## Try it

**Look around in the demo:** [demo.rooksaga.com](https://demo.rooksaga.com) shows an invented bakery with four shops. You need no account, and you cannot break anything.

**Or run it yourself.** You need a computer with [Docker](https://docs.docker.com/engine/install/), also a small one such as a Raspberry Pi:

    mkdir rooksaga && cd rooksaga
    curl -LO https://github.com/rooksaga/rooksaga/releases/latest/download/compose.yaml
    docker compose up -d
    docker compose logs app

The last line shows a code. Open `http://<address of your server>:8080`, enter it and make your account. [The guide](install/README.md) goes on from there: https, your own sign-in, updates and the way back.

Rooksaga is young. The first public version came out at the end of December 2026, so make backups (Settings, Backup), and [tell us](https://github.com/rooksaga/rooksaga/issues) what does not work. To hear about new versions, choose Watch, Custom, Releases at the top of this page.

## Why another list?

Your tools know that a server is running. They do not know that it has to stay on until dawn, because the cameras send their pictures at night. One person knows that, and everybody calls them.

Lists of servers usually fail in the same few ways. Rooksaga is built against them:

| What goes wrong | What Rooksaga does |
|---|---|
| The list is old the day after. | It reads your tools again and shows each difference as a question, with now and after beside each other. |
| One wrong entry, and nobody trusts it. | Every fact says where it comes from and how sure it is. A guess never looks like a fact. |
| It belongs to nobody. | A gap goes to the person who looks after that thing, as one small question. |

## Look inside

<table>
<tr>
<td width="62%" valign="top">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/pictures/proof-night.webp">
    <img src=".github/pictures/proof.webp" alt="A question: Update gallery-01 with 1 change? Memory is 8 GB now and 16 GB after you accept, says Proxmox. The buttons are Accept, Change, and No, leave it as it is.">
  </picture>
  <p><b>A report is not a fact yet.</b> A tool says that a machine has more memory. You see what is recorded now, what it would be afterwards and who says so. It becomes knowledge when you accept it.</p>
  <p><b>Each fact says how sure it is:</b></p>
  <ul>
    <li><b>Confirmed:</b> a person checked it and said yes.</li>
    <li><b>Observed:</b> a system reported it.</li>
    <li><b>Reported:</b> somebody told us.</li>
    <li><b>Inferred:</b> concluded, and still to be checked.</li>
    <li><b>Unknown:</b> a gap that stays visible until somebody can fill it.</li>
  </ul>
</td>
<td width="38%" valign="top">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/pictures/live-night.webp">
    <img src=".github/pictures/live.webp" alt="The page of the storage server on a phone. Right now it works, has been running for 41 days and uses 7 % of its processor. Below is what depends on it.">
  </picture>
  <p><b>How is it right now?</b> Rooksaga asks your tools at that moment. The answer is shown and never stored.</p>
</td>
</tr>
</table>

There are more pictures on [rooksaga.com](https://rooksaga.com), with the map of how everything depends on each other.

## What works today

- **Impact.** What stops if you switch something off, who uses it, and when a restart fits.
- **A map in layers,** from what people do down to the network cable. It works on a phone too.
- **Several sources, one record.** If two tools disagree, both stay visible until somebody decides.
- **Articles** beside the things they describe, in libraries with their own readers.
- **Who does what.** Who decides about a service, who repairs it, and small tasks for what is missing.
- **Incidents and planned outages.** What failed and what helped, and what is meant to be off.
- **Devices and contracts.** Where a device is, how long it gets updates, what a contract costs and when it ends.
- **AI, if you want it.** Connect Claude or ChatGPT through MCP. An assistant sees what its person may see, and it suggests. A person decides. Everything important works without AI.
- **Your backups.** Which copies a service needs, and which of them were seen, checked or brought back.
- **Its own backup** as a file or every night to a share, encrypted if you want.

It is a configuration management database (CMDB) that also keeps the reasons, the people and the proof.

## What it reads

Proxmox, Proxmox Backup Server, UniFi, Node64, Ansible, Loki, SNMP, Authentik, Traefik, Nginx Proxy Manager, Pi-hole, AdGuard Home and Uptime Kuma. Some of them were only tried in a test so far. It reads them and has no function to change them.

The names belong to their owners. None of them is a partner of this project.

## For developers

Rooksaga is one application in Python. It uses FastAPI, a toolkit for web applications, and keeps its data in a PostgreSQL database. The pages are plain JavaScript, so nothing has to be built before they run.

| | |
|---|---|
| [Architecture](ARCHITECTURE.md) | How it is built, and what was decided |
| [Development](DEVELOPMENT.md) | Start the preview on your own computer, with invented data only |
| [App Store](APP_STORE.md) | How a connection to another tool is built |
| [Sign-in](SSO.md) | How to use an access provider with OpenID Connect |
| [Exchange format](model/README.md) | The open draft format for services and knowledge, which works without Rooksaga |

## Help us

Tell us what you miss or what does not work in an [issue](https://github.com/rooksaga/rooksaga/issues), with invented examples only, because everybody can read it. Code from others has to wait until there is an agreement for contributors. [How to contribute](CONTRIBUTING.md) says more.

Did you find a security problem? Please [report it in private](SECURITY.md).

## Licence

Copyright 2026 the Rooksaga contributors. Each part says what you may do with it:

| Part | Licence |
|---|---|
| The application, with its connectors, pages and articles | [GNU Affero General Public License, version 3](LICENSE) only |
| [model/](model/README.md): catalog, schemas, tools and tests | [Apache License 2.0](model/LICENSE-APACHE-2.0.txt) |
| [model/](model/README.md): its texts | [CC BY 4.0](model/LICENSE-CC-BY-4.0.txt) |
| [fonts/](fonts/) | The licence beside each font |

In short, and without replacing the licence: you may use, change and share Rooksaga, also in a company. If you pass on a changed version, or let others use it over a network, you have to give them its source code under the same licence. There is no warranty.

The licences cover the code and the texts, not the name Rooksaga or its logo.

Rooksaga is a private hobby project: [legal notice](https://rooksaga.com/legal-notice) and [privacy policy](https://rooksaga.com/privacy-policy).
