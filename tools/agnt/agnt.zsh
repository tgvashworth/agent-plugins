# Source this after Worktrunk's shell integration. The CLI remains usable without it.
agnt() {
  local agnt_directory_file
  agnt_directory_file=$(mktemp -t agnt-directory) || return
  AGNT_CWD_FILE="$agnt_directory_file" "$HOME/.local/bin/agnt" "$@"
  local agnt_result=$?
  if [[ -s "$agnt_directory_file" ]]; then
    local agnt_directory
    IFS= read -r agnt_directory < "$agnt_directory_file"
    [[ -d "$agnt_directory" ]] && builtin cd -- "$agnt_directory"
  fi
  command rm -f -- "$agnt_directory_file"
  return "$agnt_result"
}
