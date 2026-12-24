#!/usr/bin/env bash
# The automatic backup against a real Samba and a real NFS server, both in one container that is gone afterwards.
# CARRY names a folder with backups that go to each of them and come back.
set -euo pipefail
docker run --rm -i --user 0 --memory 700m --tmpfs /srv/smb/small:size=400k,mode=1777 ${CARRY:+-v "$CARRY:/carry"} --entrypoint sh -v "$PWD/check_targets.py:/check_targets.py:ro" "${ROOKSAGA_IMAGE:?Name the image}" -es <<'IN'
apt-get update >/dev/null; apt-get install -y --no-install-recommends samba rpcbind nfs-ganesha nfs-ganesha-mem libnfs-utils >/dev/null 2>&1
mkdir -p /srv/smb/rook /srv/smb/closed /srv/nfs /run/ganesha /var/lib/nfs/ganesha; useradd -M dome; printf 'made-up-pass\nmade-up-pass\n' | smbpasswd -s -a dome >/dev/null; chown dome /srv/smb/rook
printf '[global]\n server role = standalone server\n smb ports = 445\n disable netbios = yes\n[stars]\n path = /srv/smb\n read only = no\n valid users = dome\n' > /etc/samba/smb.conf
cat > /etc/ganesha/ganesha.conf <<S
NFS_CORE_PARAM { allow_set_io_flusher_fail = true; Protocols = 3; mount_path_pseudo = false; NFS_Port = 2049; MNT_Port = 20048; Enable_NLM = false; Enable_RQUOTA = false; }
EXPORT { Export_Id = 7; Path = /srv/nfs; Pseudo = /srv/nfs; Protocols = 3; Transports = TCP; Access_Type = RW; Squash = No_Root_Squash; SecType = sys; PrivilegedPort = false; FSAL { Name = MEM; } }
MEM { Inode_Size = 1048576; }
S
rpcbind -w; smbd -D; ganesha.nfsd -L /tmp/ganesha.log -f /etc/ganesha/ganesha.conf -N NIV_WARN
for i in 1 2 3 4 5 6 7 8 9 10; do rpcinfo -t 127.0.0.1 100003 3 >/dev/null 2>&1 && break; sleep 1; done
cd /app; PYTHONPATH=/app python -B /check_targets.py prepare; PYTHONPATH=/app setpriv --reuid 10001 --regid 10001 --clear-groups python -B /check_targets.py
if [ -d /carry ]; then PYTHONPATH=/app python -B /check_targets.py carry; chmod 644 /carry/from-*; fi
IN
