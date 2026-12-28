#!/bin/bash
set -e
pnpm install --frozen-lockfile
# DB schema push is opt-in only (audit Low): a merge must never silently
# migrate whatever DATABASE_URL happens to point at. Set
# ALLOW_POST_MERGE_DB_PUSH=1 explicitly for a reviewed schema change.
if [ "${ALLOW_POST_MERGE_DB_PUSH:-}" = "1" ]; then
  pnpm --filter db push
else
  echo "post-merge: skipping DB schema push (set ALLOW_POST_MERGE_DB_PUSH=1 to opt in)"
fi
