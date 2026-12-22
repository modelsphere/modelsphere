# CloudNativePG。三层,刻意分开装:
#
#   setup         operator 本体(上游 OCI chart,同 observability/prom-stack 的做法)
#   plugin        barman-cloud 备份插件(CNPG-I,依赖集群里已有的 cert-manager 签发 mTLS 证书)
#   cluster       数据库实例本身(我们自己的 manifest,在 cluster/)
#   pooler        PgBouncer(pooler/,**默认装**:应用 chart 的默认连接地址指向它,
#                 装了才不用每个集群先确认一遍。空载时零后端连接,代价是两个小 pod)
#
# 分开的理由:operator 升级、插件升级、数据库变更(实例数/资源/备份策略)、连接池
# 是四件互不相干的事。塞进一个 helm release 会导致改一行资源就顺带滚 operator。
#
# `make install` runs all of it in order: preflight → setup → plugin → init-db
# (init-db = app-secret → cluster → pooler, each only when missing).

VERSION        ?= 0.29.0     # operator chart(appVersion 1.30.0)
# When bumping VERSION: also bump the digest-pinned PgBouncer image in pooler/pooler.yaml
# (it does not follow the operator) and pre-pull it on the database nodes.
PLUGIN_VERSION ?= 0.8.0      # barman-cloud plugin chart(appVersion v0.15.0)
NS             ?= cnpg-system
DB_NS          ?= middleware
# Cluster 名(与 cluster/cluster.yaml 一致). No comment on the line itself: the blanks
# before it would become part of the value and break names built from it.
CL             ?= cnpg
CL_SECRET      ?= cnpg-rw    # bootstrap 凭证,故意与 RW Service 同名(见 cluster.yaml)
# 首个使用者是 H3。要加别的业务:改这两个变量再跑 app-secret,库本身在
# cluster.yaml 的 bootstrap.initdb 里声明(或用 Database CRD 增量加)。
APP_USER       ?= h3
APP_DB         ?= minimaxh3

# 目录名 cluster/ 跟 target 名 cluster 撞车,不声明 .PHONY 的话 make 会认为
# 「目标已存在且比依赖新」直接跳过,输出 "make: 'cluster' is up to date." —— 踩过。
.PHONY: install setup plugin cluster cluster-dry pooler pooler-dry status backup-now

# ── operator ──────────────────────────────────────────────────────────

# Everything, pooler included. On a cluster that already has the database this
# upgrades the operator and the plugin, leaves the database alone and adds the
# pooler if it is missing. A recipe rather than prerequisites: with `make -j`,
# prerequisites would run at the same time.
# setup and plugin stay separate targets, for upgrading one of them alone.
install:
	$(MAKE) --no-print-directory preflight
	$(MAKE) --no-print-directory setup
	$(MAKE) --no-print-directory plugin
	$(MAKE) --no-print-directory init-db

setup:
	helm upgrade --install --namespace ${NS} --create-namespace \
	     cnpg oci://ghcr.io/cloudnative-pg/charts/cloudnative-pg --version ${VERSION} -f ./overrides.yaml --wait

# ── 备份插件 ──────────────────────────────────────────────────────────
# 装在 operator 同 ns:插件的 Service 名和证书 SAN 是写死的,operator 按固定
# 名字找它。
plugin:
	helm upgrade --install --namespace ${NS} \
	     barman-cloud oci://ghcr.io/cloudnative-pg/charts/plugin-barman-cloud --version ${PLUGIN_VERSION} --wait

# ── 业务账号 ──────────────────────────────────────────────────────────
# The h3 credentials CNPG bootstraps with. The Secret is named after the direct
# Service (cnpg-rw) because H3 charts from before `database.fromSecret.host` read
# the host out of that name. Current charts do not, and default to the pooler;
# the name stays because running releases and their RBAC refer to it.
#
# 密码来源:显式传入 > 随机生成。
#   APP_PASSWORD=xxx make app-secret     # 已有业务要沿用原密码时用
#   make app-secret                       # 全新部署,随机生成
#
# 不要加"从集群里某个已有 Secret 复制"这种分支 —— 名字撞上不相干的 Secret 时
# 会静默复用别人的密码,而且看不出来。要沿用就显式传。
#
# 幂等:已存在就不动。initdb 之后改这个 Secret **不会**改动库里的密码,
# 那样只会让 Secret 和库分叉、业务认证失败。
#
# ⚠️ 这个 Secret 是业务拿密码的唯一出口,别手滑删掉。真删了要进库
#    `ALTER ROLE h3 PASSWORD '...'` 重设,再把新密码写回来。
.PHONY: app-secret
app-secret:
	@if kubectl -n ${DB_NS} get secret ${CL_SECRET} >/dev/null 2>&1; then \
	  echo "${CL_SECRET} 已存在,跳过(initdb 后改它不会改库里的密码)"; \
	else \
	  pw="$${APP_PASSWORD}"; src="显式传入"; \
	  if [ -z "$$pw" ]; then \
	    pw=$$(head -c 32 /dev/urandom | base64 | tr -d '/+=' | head -c 24); \
	    src="随机生成"; \
	  fi; \
	  kubectl -n ${DB_NS} create secret generic ${CL_SECRET} \
	    --type=kubernetes.io/basic-auth \
	    --from-literal=username=${APP_USER} \
	    --from-literal=password="$$pw" >/dev/null; \
	  echo "${CL_SECRET} 已创建(user=${APP_USER}),密码来源: $$src"; \
	fi

.PHONY: app-uri
# Prints the connection string through the pooler, password included in clear text.
app-uri:
	@echo "postgresql://${APP_USER}:$$(kubectl -n ${DB_NS} get secret ${CL_SECRET} -o jsonpath='{.data.password}' | base64 -d)@${CL}-pooler-rw.${DB_NS}.svc.cluster.local:5432/${APP_DB}"

# ── 数据库实例 ────────────────────────────────────────────────────────
# 先 dry 看一眼再 apply(服务端 dry-run 会跑 CRD 校验和 webhook,能提前发现
# 废弃字段告警)。目录内新增文件无需改本 Makefile。
cluster-dry:
	kubectl apply -n ${DB_NS} -f ./cluster/ --dry-run=server

cluster:
	kubectl apply -n ${DB_NS} -f ./cluster/

# ── Connection pooler ─────────────────────────────────────────────────
# Kept out of cluster/ on purpose: `make cluster` re-applies the Cluster CR, and
# adding a Pooler must never ride along with a database spec change.
pooler-dry:
	kubectl apply -n ${DB_NS} -f ./pooler/ --dry-run=server

# 默认安装的一部分(见文件头的安装顺序)。必须在 cluster 之后:Pooler 引用的是
# 已存在的 Cluster,operator 还要在主库上建鉴权角色和查询函数。
pooler:
	kubectl apply -n ${DB_NS} -f ./pooler/

# ── Used by `make install` and by helmfile (enabled.cloudnativePg) ─────
# Checked before anything is installed: a missing CRD fails the plugin's install
# half way, and a missing StorageClass only shows up as pods that stay Pending.
.PHONY: preflight init-db
preflight:
	@kubectl get crd certificates.cert-manager.io issuers.cert-manager.io \
	  podmonitors.monitoring.coreos.com >/dev/null || { \
	  echo "cloudnative-pg needs cert-manager and the prometheus-operator CRDs, see README.md"; exit 1; }
	@kubectl get storageclass ceph-block ceph-bucket >/dev/null || { \
	  echo "cloudnative-pg needs the ceph-block and ceph-bucket StorageClasses"; exit 1; }

# Creates what is missing and re-applies nothing: changing a running database or
# its pooler stays a deliberate `make cluster` / `make pooler`. Adding a Pooler
# to an existing database restarts nothing. A failed lookup must stop here, not
# count as "not there yet".
init-db:
	@db=$$(kubectl -n ${DB_NS} get clusters.postgresql.cnpg.io ${CL} --ignore-not-found -o name) || exit 1; \
	if [ -n "$$db" ]; then \
	  echo "database: already exists, left alone (change it with: make cluster)"; \
	else \
	  kubectl create namespace ${DB_NS} --dry-run=client -o yaml | kubectl apply -f - && \
	  $(MAKE) --no-print-directory app-secret && \
	  $(MAKE) --no-print-directory cluster && \
	  echo "database: created. Once 'make status' shows 3/3 healthy, run 'make backup-now': until then it has no base backup to restore from" || exit 1; \
	fi; \
	pooler=$$(kubectl -n ${DB_NS} get poolers.postgresql.cnpg.io ${CL}-pooler-rw --ignore-not-found -o name) || exit 1; \
	if [ -n "$$pooler" ]; then \
	  echo "pooler: already exists, left alone (change it with: make pooler)"; \
	else \
	  $(MAKE) --no-print-directory pooler; \
	fi

# Runs preflight and init-db against a fake kubectl; needs no cluster.
.PHONY: test
test:
	./test_init_db.sh

status:
	kubectl -n ${DB_NS} get cluster,pod,pvc -l cnpg.io/cluster=cnpg
	@echo
	kubectl -n ${DB_NS} get objectstore,scheduledbackup,backup

# 手工触发一次基础备份(验证归档链路、或下线前留一份时用)。
# 用 create 而不是 apply:Backup 用 generateName,每次要一个新对象。
backup-now:
	kubectl -n ${DB_NS} create -f ./backup-now.yaml
