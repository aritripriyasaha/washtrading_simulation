TENDERMINT := $(shell which tendermint)

clean:
	@if [ -d shared ]; then rm -rf shared; fi
.PHONY: clean

build-image:
	docker build --tag chiplet-trust-eval chiplet-trust-eval
.PHONY: build-image

gen-config:
	@if ! [ -d shared ]; then mkdir shared; fi
	@if ! [ -f shared/tendermint ]; then cp $(TENDERMINT) shared; fi
	@if ! [ -f shared/node0/config/genesis.json ]; then docker run --rm -v $(CURDIR)/shared:/tendermint:Z tendermint/localnode testnet --config /etc/tendermint/config-template.toml --o . --starting-ip-address 192.168.10.100; fi
.PHONY: gen-config

localnet-start: localnet-stop build-image gen-config
	docker-compose up
.PHONY: localnet-start

localnet-stop:
	docker-compose down
.PHONY: localnet-stop