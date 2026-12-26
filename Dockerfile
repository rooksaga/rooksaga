FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir 'markdown-it-py==4.4.0' 'Pillow==13.0.0' 'PyYAML==6.0.3'
RUN pip install --no-cache-dir 'fastapi>=0.120,<1' 'pydantic>=2.10,<3' 'psycopg[binary]>=3.2,<4' 'uvicorn>=0.35,<1'
RUN pip install --no-cache-dir 'Authlib>=1.6.6,<2' 'httpx>=0.28,<1' 'itsdangerous>=2.2,<3' 'cryptography>=45'
# 2.x would also switch the sign-in to another HTTP library. That is a change of its own.
RUN pip install --no-cache-dir 'mcp==1.30.0'
# SNMP in plain Python, with one small dependency. Both have a two clause BSD licence.
RUN pip install --no-cache-dir 'pysnmp==7.1.38'
# SMB for the automatic backup, in plain Python under the MIT licence.
RUN pip install --no-cache-dir 'smbprotocol==1.18.0'
# Encrypts and opens the backups. The same tool that a person can use without Rooksaga. And NFS, a library under the LGPL.
RUN apt-get update && apt-get install -y --no-install-recommends age libnfs14 && rm -rf /var/lib/apt/lists/*
COPY auth.py vault.py versions.py oidc_plugin.py sign_in_check.py sessions.py api.py evidence.py 001.sql 002.sql 003.sql 004.sql 005.sql 006.sql 007.sql 008.sql 009.sql 010.sql 011.sql 012.sql 013.sql 014.sql 015.sql 016.sql 017.sql 018.sql 019.sql 020.sql 021.sql 022.sql 023.sql 024.sql 025.sql 026.sql 027.sql 028.sql 029.sql 030.sql 031.sql 032.sql 033.sql 034.sql 035.sql 036.sql 037.sql 038.sql 039.sql 040.sql 041.sql 042.sql 043.sql 044.sql 045.sql 046.sql 047.sql 048.sql 049.sql 050.sql 051.sql 052.sql 053.sql 054.sql 055.sql 056.sql 057.sql 058.sql 059.sql 060.sql 061.sql 062.sql 063.sql 064.sql 065.sql 066.sql 067.sql 068.sql 069.sql 070.sql 071.sql 072.sql runs.py schedule.py findings.py wiring.py rules.py parts.py live.py ci_page.py networks.py live.js ci_page.js starter.py starter.js autopilot.py autopilot.js reading.py read.html read.js offers.py offers.js operate.py noted.py questions.py questions.js backups.py backups.js lookup.py lookup.js leaving.py used.py handover.py duties.py assign.py handover.js duties.js assign.js ways.py mentions.py mentions.js lessons.py lessons.js told.py told.js ends.py ends.js move.py move.js compared.py said.py said.js veil.py logs.py logs.js successor.py doubles.py written.py signins.py subscribed.py inside.py storage.py known_accounts.py incidents.py incidents.js ranks.py ranks.js together.js pick.js appstore.js attributes.py units.js people.py people.js tasks.py tasks.js care.py agents.py groups.py overview.py quality.py proposals.py together.py locations.py amend.py proposals.js decide.js parts.js wall.js own_report.js talk.js follow.js purpose.js planned.js restart.js outages.js feedback.py feedback.js contracts.py owned.py fields.js owned.js libraries.py libraries.js components.py installed.py components.js installed.js find.py hours.py planned.py restart.py outages.py alerts.py clock.py public_names.py applications.py advice.py cards.py keeping.py rescue.py nightly.py named.py targets.py emergency.py containers.py public_names.js applications.js advice.js cards.js keeping.js rescue.js connect.js sources.js catalogue.py catalogue.js own_report.py talk.py follow.py purpose.py computer.sh dots.py editing.py door.py words.py words.json look.py look.js look.css mypage.py personal.py connecting.py interview.py mypage.js personal.js interview.js overview.js agents.js agent_read.py mcp_server.py impact.py usage.py reconcile.py shared_graph.py graph.js detail.js map.js walk.js layers.js bar.js articles.py inventory_guide.json inventory.py discovery.py integrations.py migrate.py dashboard.html card.html icon.png ./
COPY apps/ ./apps/
COPY websites.py providers.py several.py ./
COPY exchange.py knowledge.json bridges.json articles.js ./
COPY adapters/ ./adapters/
COPY fonts/ ./fonts/
COPY LICENSE ./
COPY model/ ./model/
ARG REVISION=local
ARG BRANCH=local
ARG VERSION=local
ENV BUILD_REVISION=$REVISION BUILD_BRANCH=$BRANCH BUILD_VERSION=$VERSION
LABEL org.opencontainers.image.title="Rooksaga" org.opencontainers.image.version=$VERSION org.opencontainers.image.revision=$REVISION org.opencontainers.image.source="https://github.com/rooksaga/rooksaga" org.opencontainers.image.licenses="AGPL-3.0-only"
RUN install -d -m 700 -o 10001 /var/lib/muninn-private /var/lib/rooksaga-key
USER 10001
CMD ["uvicorn","api:app","--host","0.0.0.0","--port","8080","--no-access-log"]
