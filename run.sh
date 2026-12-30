#!/usr/bin/env bash
# Inicialização rápida do Monitor de Investimentos BR
set -e

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV_DIR="${VENV_DIR:-$APP_DIR/.venv}"
PORT="${PORT:-8501}"
HOST="${HOST:-localhost}"

echo "=============================================="
echo "  Monitor de Investimentos — Brasil"
echo "=============================================="

if [ ! -x "$VENV_DIR/bin/python" ]; then
  echo "Criando ambiente virtual em $VENV_DIR ..."
  python3 -m venv "$VENV_DIR"
fi

echo "Verificando dependências..."
"$VENV_DIR/bin/pip" install --quiet -r "$APP_DIR/requirements.txt"

if [ ! -f "$APP_DIR/data/cotacoes.csv" ]; then
  echo "Coletando cotações iniciais (se houver internet)..."
  (cd "$APP_DIR" && "$VENV_DIR/bin/python" -m src.coleta) || \
    echo "Aviso: não foi possível coletar agora. Você pode coletar pela interface."
fi

echo ""
echo "Iniciando interface em http://$HOST:$PORT"
echo "Pressione Ctrl+C para encerrar."
echo "=============================================="

cd "$APP_DIR"
exec "$VENV_DIR/bin/streamlit" run "$APP_DIR/app.py" \
  --server.port "$PORT" \
  --server.address "$HOST" \
  --server.headless true \
  --browser.gatherUsageStats false
