# 함께 쓰는 방에 파드를 만들고, 이번에 만든 그 파드만 지움(bash와 zsh에서 source로 씀. 쓰는 쪽에서 ns를 정해 둠)
# 이름이 아니라 만들 때 받은 UID로 지우므로, 같은 이름의 앞선 파드나 남의 파드는 지워지지 않음. 지우기의 trap은 이 함수들로만 걺

# own_pod_make <이름> < 파드 정의(yaml·json). 만든 파드의 UID를 냄. 같은 이름이 이미 있으면 그대로 두고 실패함(apply는 앞선 것을 이어받으므로 쓰지 않음)
own_pod_make() {
  kubectl -n "$ns" create -f - -o 'jsonpath={.metadata.uid}' && return 0
  echo "파드 $1 을 만들지 못함. 이미 있는 것이면 지우지 않고 멈춤(누구의 것인지 먼저 볼 것: kubectl -n $ns get pod $1). 지워지는 중이면 잠시 뒤 다시" >&2
  return 1
}

# own_pod_drop <이름> <UID>. UID가 비었으면(만들지 못했으면) 아무것도 하지 않음. 지금 그 이름이 다른 파드면 서버가 거절함
own_pod_drop() {
  [ -n "$2" ] || return 0
  printf '{"apiVersion":"v1","kind":"DeleteOptions","preconditions":{"uid":"%s"}}' "$2" | kubectl delete --raw "/api/v1/namespaces/$ns/pods/$1" -f - >/dev/null 2>&1 || true
}
