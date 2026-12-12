#!/bin/sh
# Bird Atelier: start the Bird Runner in this Railway Sandbox (idempotent). Installed at /opt/bird-atelier/start.sh in
# the golden checkpoint (scripts/atelier_golden.py); run once per boot by birds/workshop/railway.py (``start``):
# neither the kernel rule nor the process survives a checkpoint.
# 1. only root (the runner and its package gate) may send out of eth0. The VM itself has open Internet through
#    Railway's NAT; jailed runs have no interface at all; this rule closes the NAT to any other uid as well.
nft list table inet bird >/dev/null 2>&1 || {
  nft add table inet bird &&
  nft add chain inet bird out '{ type filter hook output priority 0; policy accept; }' &&
  nft add rule inet bird out oifname eth0 meta skuid != 0 counter drop; } || { echo "nft-failed"; exit 1; }
# 1b. Bird's engine, when the image has it: its installed tree checked against its manifest (sha256), the seal written
#     only when it matches (docs/ENGINE.md « Image »); without the seal the engine is never started
[ -x /opt/bird-engine/verify.sh ] && { /opt/bird-engine/verify.sh >/dev/null 2>&1 || echo "engine-not-verified"; }
# 2. the runner, detached, output redirected (a held output would keep the command, and the machine, alive); its
#    settings and its own token come from the sandbox's variables, given at create
#    its log names the sessions and the hosts they asked for: root only (a jailed run sees the VM's /var/log)
pgrep -x -f "/usr/bin/python3 -I /opt/bird-runner/runner.py" >/dev/null || (cd / && : >/var/log/bird-runner.log && chmod 600 /var/log/bird-runner.log && setsid env PATH=/usr/local/bin:/usr/bin:/bin \
  /usr/bin/python3 -I /opt/bird-runner/runner.py >/var/log/bird-runner.log 2>&1 </dev/null &)
i=0; while [ $i -lt 50 ]; do curl -fsS -m 1 http://127.0.0.1:8080/healthz && exit 0; i=$((i+1)); sleep 0.2; done
echo "runner-not-ready"; tail -3 /var/log/bird-runner.log; exit 1
