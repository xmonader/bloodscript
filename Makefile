.PHONY: check gate fuzz clean install

check:
	./scripts/check.sh

gate:
	blood check
	blood lint
	blood test

fuzz:
	blood test --fuzz 500 -k "tape fuzz"
	blood test --seeds 500 -k "compiler and VM fuzz"

clean:
	rm -rf .work/check-logs

install:
	blood build bloodscript_cli.main -o .work/bloodscript-release --release
	mkdir -p "$(HOME)/.local/bin"
	cp .work/bloodscript-release "$(HOME)/.local/bin/bloodscript"
	chmod +x "$(HOME)/.local/bin/bloodscript"
