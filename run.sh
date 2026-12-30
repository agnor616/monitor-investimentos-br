#!/usr/bin/env bash
# Script de inicialização rápida do Monitor de Investimentos BR
set -e

VENV_DIR="${VENV_DIR:-$HOME/.venvs/ml}"
APP_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "=============================================="
echo "  Monitor de Investimentos — Brasil"
echo "=============================================="

# 1. Verificar/criar ambiente virtual
if [ ! -x "$VENV_DIR/bin/python" ]; then
  echo "Criando ambiente virtual em $VENV_DIR ..."
  python3 -m venv "$VENV_DIR"
fi

# 2. Instalar dependências
echo "Instalando dependências..."
"$VENV_DIR/bin/pip install --quiet -r "$APP_DIR/requirements.txt"

# 3. Coletar cotações iniciais (se o CSV não existir)
if [ ! -f "$APP_DIR/data/cotacoes.csv" ]; then
  echo "Coletando cotações iniciais..."
  "$VENV_DIR/bin/python" -m src.coleta
fi

# 4. Iniciar o Streamlit
echo ""
echo "Iniciando interface em http://localhost:8501"
echo "Pressione Ctrl+C para encerrar."
echo "=============================================="
"$VENV_DIR/bin/streamlit" run "$APP_DIR/app.py" \
  --server.port 8501 \
  --browser.gatherUsageStats false
