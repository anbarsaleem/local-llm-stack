#!/bin/bash
if [ -n "$GH_TOKEN" ]; then
    printf 'https://x-access-token:%s@github.com\n' "$GH_TOKEN" > "$HOME/.git-credentials"
    chmod 600 "$HOME/.git-credentials"

    _gh_cfg="${XDG_CONFIG_HOME:-$HOME/.config}/gh"
    mkdir -p "$_gh_cfg"
    # GH_USER is optional: gh can look the login up from the token itself.
    _gh_user="${GH_USER:-$(GH_TOKEN="$GH_TOKEN" gh api user --jq .login 2>/dev/null)}"
    printf 'github.com:\n    oauth_token: %s\n    git_protocol: https\n    user: %s\n' \
        "$GH_TOKEN" "$_gh_user" > "$_gh_cfg/hosts.yml"
    chmod 600 "$_gh_cfg/hosts.yml"
fi
exec hermes gateway run
