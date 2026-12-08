PYTHON ?= .venv/bin/python
SKILL ?= hx-code-review
VERSION ?= 1.0.0

.PHONY: test package release tag clean

test:
	PYTHON=$(PYTHON) ./scripts/validate.sh

package:
	$(PYTHON) skills/$(SKILL)/scripts/package_skill.py \
		--skill-dir skills/$(SKILL) \
		--out-dir dist

release:
	$(PYTHON) skills/$(SKILL)/scripts/package_skill.py \
		--skill-dir skills/$(SKILL) \
		--out-dir dist \
		--version $(VERSION)
	@echo "本地包已生成。确认后执行："
	@echo "  make tag SKILL=$(SKILL) VERSION=$(VERSION)"
	@echo "  git push origin HEAD --tags"

tag:
	@git rev-parse -q --verify "refs/tags/$(SKILL)/v$(VERSION)" >/dev/null && \
		echo "tag 已存在：$(SKILL)/v$(VERSION)" || \
		git tag -a "$(SKILL)/v$(VERSION)" -m "$(SKILL) $(VERSION)"
	@echo "tag：$(SKILL)/v$(VERSION)"

clean:
	rm -rf dist review-output
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
