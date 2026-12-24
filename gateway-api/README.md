
```
.
├── example/                # Just a gateway & route as example, nothing but test
├── internal/               # Internal gateway & host-based routes for Prometheus, Grafana, Alertmanager, etc.
├── openresty/              # The core inference stack entry through openresty
├── higress/                # routes /v1 on the same Gateway to Higress (only with enabled.higress)
├── README.md               # CURRENT FILE
└── standard-install.yaml   # K8S Gateway API v1.6.1 install resource
```


## Gateway class

- `cilium`
