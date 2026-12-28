#!/bin/zsh -f
set -eu
umask 077
cd -- "${0:A:h}/.."
url=http://127.0.0.1:8788/
ready() { /usr/bin/curl --max-time 3 --noproxy '*' -fsS "$url" 2>/dev/null | /usr/bin/grep 'name="market-token"' >/dev/null; }
if ready; then
  open "$url"
  exit 0
fi
echo "QuantPact · 市场研究与公众号创作 $url"
echo "按 Control + C 关闭页面服务。收盘更新由系统独立执行。"
(
  for i in {1..30}; do
    sleep 0.5
    if ready; then open "$url"; exit 0; fi
  done
) &
exec .venv/bin/quantpact quotes --port 8788
