# What is new

## 0.5.0 · 31 December 2026

- **Sign in with your access provider from the first minute.** The first page has a third way, "Use your access provider". You sign in there once as a test, and nothing counts before that worked. If a value is wrong, Rooksaga says which one. There is no password that only Rooksaga knows. [How to do it](https://github.com/rooksaga/rooksaga/tree/develop/install).
- **Began with a password? Switch later.** The App Store offers it right after a test that worked. You stay the same person, with your tasks and your history. Assistants have to be connected again.
- **A ready file for Authentik,** and a list of settings for every other access provider.
- **A role for Ansible** installs Rooksaga, and a second run changes nothing.
- **One of several is enough.** Say that two name servers do the same work and that one is enough. Before a restart Rooksaga then says what keeps running, that there is no reserve until the machine is back, and what both of them need. If no tool can see the other one, it says "Look first".
- **Assistants** can suggest such a group. A person decides.

## 0.4.0 · 29 December 2026

**The first version for everybody.** Anybody can fetch the image, for common servers (amd64) and for small computers such as a Raspberry Pi (arm64). [How to install it](https://github.com/rooksaga/rooksaga/tree/develop/install).

- **Backup is a service.** Say once for each service what happens if it is gone for good. Rooksaga says which copies that needs and which of them it has seen, checked or brought back. It reads the jobs of Proxmox VE and what really arrived in Proxmox Backup Server.
- **A safe update.** Before the database is converted, Rooksaga makes a copy of it. If a step fails, nothing is changed, and the version before can run again.
- **Https with one name.** A second file starts Caddy in front, which gets the certificate by itself.
- **Can Rooksaga reach it?** At each connection a button tries the name, the port and the answer, and says which one does not work.
- **The first page** asks what you need, and says whether your services work.
- **A demo without a sign-in.** One line opens an installation with invented records to everybody, only to read. [Look at ours](https://demo.rooksaga.com).
- **Retire with one button** what is gone. Open points no longer stop it.
- **What a tool knows better.** Rooksaga says when a machine is recorded as something else than your tools report.
- **One thing, two records.** Join them, also if both have a device.
- **After a move to another server** people are recognised by the key that the access provider lists.
- **Assistants** can suggest who may use a service.
- **The library** in Rooksaga explains how everything works, in 30 short articles.

## 0.3.0 · 27 December 2026

- **Start fresh or restore a backup.** The first page of an empty installation offers both. A backup needs its file and your recovery key, and no command.
- **With an access provider from the start** an administrator signs in and chooses, without a code from the log. After a restore the address and the sign-in of the new server stay, and Rooksaga asks once which of the people you are.

## 0.2.0 · 27 December 2026

- **Installation.** One file starts everything, and the first account is made in the browser. With an access provider it needs no browser at all. A backup comes back with the same file. The image is not public yet.
- **Five areas in place of eight,** and one page for each question. Lists stand in columns, and a heading sorts them.
- **State.** A service says whether it should work, concluded from what it needs. Outages are written down once and stay after they are over.
- **May I restart it?** The page of a machine says who is affected, whom to ask and which hour is good.
- **Incidents.** What does not work, who has it now and what helped. Whoever reports one sees their own services first.
- **The map in layers.** From the service down to the device, its port, its location and its contract. It can show one location, only what a service needs, and it can be taken along as text.
- **Who does what.** Responsibilities for many services at once, a new role Editor, and rules for who gives first help and who repairs.
- **People from the access provider.** Choose the account of a person before the first sign-in. Rooksaga says who may use a service, and when an account is switched off.
- **Plans.** What is only planned is shown as planned and leaves the answers about today alone.
- **New sources.** Zoho Mail, and disks, storage and folders of a machine.
- **Safety.** The browser runs only the scripts of Rooksaga, and refused sign-ins are written down.
- **After a power cut** the application and its database start again by themselves.

## 0.1.0 · 24 December 2026

The first version that is kept. What it can do:

- **Inventory.** Services, applications, machines and devices, how they depend on each other, and what stops if one of them fails.
- **Sources.** It reads from the tools you have, such as virtual machines, networks, web proxies, automation, logs and monitoring. Every fact says where it comes from. A person accepts what becomes knowledge.
- **Knowledge.** Articles with pictures, versions and somebody who keeps them up to date, in libraries for different readers.
- **Assistants.** Claude or ChatGPT can read and suggest. A person confirms each change. Your own rules in plain words tell them how things are at your place.
- **Contracts and devices.** What you pay for, until when, and who supports it.
- **Backup.** As a file or every night to a share, encrypted if you want. Restoring was tried with real data.
- **The way back.** `step-back.sh` returns to a kept release without losing a record.
