#!/usr/bin/env bash
# 生成版本 tag 并推送；不替代 CI，只做可追溯发布记录
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
VERSION="${1:-}"
if [ -z "$VERSION" ]; then
  read -r -p "版本号（如 1.1.0）: " VERSION
fi
VERSION="${VERSION#v}"

if ! git diff --quiet || ! git diff --cached --quiet; then
  echo "工作区有未提交改动，请先提交" >&2
  exit 1
fi

TAG="v$VERSION"
if git rev-parse "$TAG" >/dev/null 2>&1; then
  echo "标签 $TAG 已存在" >&2
  exit 1
fi

git tag -a "$TAG" -m "release $TAG"
git push origin main
git push origin "$TAG"
echo "已发布 $TAG，请把本次 CHANGELOG 摘要补充到 Gitee Release。"
