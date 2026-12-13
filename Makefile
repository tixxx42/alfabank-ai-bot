# make help — список команд
PYTHON := .venv/bin/python
BIN := .venv/bin
PERSONA ?= student

.PHONY: help setup demo chat eval test bank data clean

help:
	@echo "setup — создать .venv и поставить пакет (python3 -m venv .venv && pip install -e .[dev])"
	@echo "demo  — всё демо: данные, мок API Альфы, чат Streamlit"
	@echo "chat  — агент в консоли; QUERY=\"…\" для одного вопроса"
	@echo "eval  — 10 запросов из ТЗ; PERSONA=multibank, NO_LLM=1"
	@echo "test  — все тесты"
	@echo "bank  — только мок API Альфы"
	@echo "data  — перегенерировать демо-данные"
	@echo "clean — удалить .venv, logs и сгенерированные данные"

setup:
	python3 -m venv .venv
	$(BIN)/pip install -e ".[dev]"

demo: $(BIN)/alfa-demo
	$(BIN)/alfa-demo

chat: $(BIN)/alfa-chat $(BIN)/alfa-mock-bank
	$(BIN)/alfa-chat $(if $(QUERY),--query "$(QUERY)",) $(if $(TRACE),--trace,)

eval: $(BIN)/alfa-eval $(BIN)/alfa-mock-bank
	$(BIN)/alfa-eval --persona $(PERSONA) $(if $(NO_LLM),--no-llm,)

test: $(BIN)/pytest
	$(BIN)/pytest

bank: $(BIN)/alfa-mock-bank
	$(BIN)/alfa-mock-bank

data: $(BIN)/alfa-gen-data
	$(BIN)/alfa-gen-data

$(BIN)/alfa-demo $(BIN)/alfa-chat $(BIN)/alfa-eval $(BIN)/pytest $(BIN)/alfa-mock-bank $(BIN)/alfa-gen-data:
	$(MAKE) setup

clean:
	rm -rf .venv logs data/generated alfa_assistant.egg-info
