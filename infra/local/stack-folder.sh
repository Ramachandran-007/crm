# Revenue OS - whose stack is this? One function, read with `.` by run-with-env.sh and by the operator steps. Not a program.
#
# Two copies of the repository on one machine have the same local stack (project revenueos-local, one data volume). This function
# ends the program with exit 2, before it changes anything, if a container of the project was started from another folder, or if
# docker does not say from which one. A project without a container belongs to nobody, and that is no refusal. It only asks docker
# for a list, and it runs nothing inside a container.
#
# REVENUEOS_REPLACE_STACK_OF=<exactly the other folder> lets one command through.
refuse_the_stack_of_another_folder() { # $1 = the name of the program, $2 = the project, $3 = infra/local of this copy
  local me="$1" project="$2" here="$3" folders folder shown first
  local no="$me: refused, nothing was changed:"
  folders="$(docker ps -a --filter "label=com.docker.compose.project=$project" \
    --format '{{.Label "com.docker.compose.project.working_dir"}}|')" \
    || { echo "$no docker does not say which folder the stack $project belongs to" >&2; exit 2; }
  while IFS= read -r folder; do
    [[ -n "$folder" ]] || continue   # no container at all
    folder="${folder%|}"
    [[ -n "$folder" ]] \
      || { echo "$no a container of the stack $project does not say which folder it belongs to, and this command comes from $here" >&2; exit 2; }
    [[ "$(realpath -m -- "$folder")" != "$(realpath -m -- "$here")" ]] || continue
    [[ "$folder" != "${REVENUEOS_REPLACE_STACK_OF:-}" ]] || continue
    printf -v shown '%q' "$folder"
    first="run 'make down' there first, or "
    [[ -d "$folder" ]] || first="that folder is gone, so "
    echo "$no the stack $project belongs to the folder $folder, and this command comes from $here. To use it from here: ${first}put REVENUEOS_REPLACE_STACK_OF=$shown in front of this one command" >&2
    exit 2
  done <<<"$folders"
}
