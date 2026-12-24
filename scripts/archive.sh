#!/usr/bin/env bash
# 지난 지문 보관함(claude/daily-archive 브랜치)을 archive/ 폴더로 받고(pull) 올린다(push).
set -euo pipefail
cd "$(dirname "$0")/.."
BRANCH=claude/daily-archive

case "${1:-}" in
  pull)
    if [ -e archive/.git ]; then
      echo "archive/ 이미 있음"
    elif git ls-remote --exit-code origin "refs/heads/$BRANCH" >/dev/null; then
      git fetch -q origin "+refs/heads/$BRANCH:refs/remotes/origin/$BRANCH"
      git worktree add -q -B "$BRANCH" archive "origin/$BRANCH"
    else
      git worktree add -q --detach archive
      git -C archive checkout -q --orphan "$BRANCH"
      git -C archive rm -rfq .
    fi
    echo "보관된 날짜: $(find archive -mindepth 1 -maxdepth 1 -type d -name '20*' | wc -l)일"
    ;;
  push)
    day="${2:?날짜 필요 (YYYY-MM-DD)}"
    mkdir -p "archive/$day"
    cp "out/$day"/*.json "out/$day"/*.html "archive/$day/"
    git -C archive add "$day"
    if git -C archive diff --cached --quiet; then echo "변경 없음"; else
      git -C archive -c user.name="Claude" -c user.email="noreply@anthropic.com" commit -qm "$day 독해 자료"
    fi
    git -C archive push -q origin "HEAD:refs/heads/$BRANCH"
    echo "보관 완료: $day"
    ;;
  *) echo "사용: archive.sh pull | push YYYY-MM-DD"; exit 2 ;;
esac
