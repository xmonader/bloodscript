.PHONY: check gate fuzz clean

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
