#!/bin/bash
if [ -n "$GH_TOKEN" ]; then
    printf 'https://x-access-token:%s@github.com\n' "$GH_TOKEN" > "$HOME/.git-credentials"
    chmod 600 "$HOME/.git-credentials"

    _gh_cfg="${XDG_CONFIG_HOME:-$HOME/.config}/gh"
    mkdir -p "$_gh_cfg"
    _gh_user="${GH_USER:-your-github-username}"
    printf 'github.com:\n    oauth_token: %s\n    git_protocol: https\n    user: %s\n' \
        "$GH_TOKEN" "$_gh_user" > "$_gh_cfg/hosts.yml"
    chmod 600 "$_gh_cfg/hosts.yml"
fi
exec hermes gateway run
