"""Captura as telas do dashboard rodando sobre o workspace sintético.

Pré-requisitos: ``pip install -r demo/requirements-docs.txt``, um Chrome/Chromium
local e o dashboard em execução:

    python -m streamlit run demo/workspace/dashboard/app.py --server.headless true
    python demo/capture_screenshots.py --output docs/img/demo --chrome /usr/bin/google-chrome
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

from playwright.sync_api import sync_playwright


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8501/")
    parser.add_argument("--output", type=Path, default=Path("docs/img/demo"))
    parser.add_argument("--chrome", default=None, help="executável do Chrome/Chromium; padrão: o do Playwright")
    parser.add_argument("--audit-id", default="DEMO-R0011")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chrome, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(args.url, wait_until="networkidle")
        page.wait_for_selector("text=GeoFusion", timeout=60_000)
        time.sleep(4)

        def go(name: str) -> None:
            page.get_by_text(name, exact=True).first.click()
            time.sleep(4)

        def shot(name: str) -> None:
            if page.locator("[data-testid='stException']").count():
                raise SystemExit(f"Exceção do Streamlit na tela {name}")
            page.screenshot(path=str(args.output / f"{name}.png"))
            print("ok", name)

        go("Home"); shot("01-home")
        go("Consulta de Via")
        page.get_by_label("Via, coordenadas ou ID").fill("R. dos Ipês")
        page.get_by_label("Número (opcional)").fill("450")
        page.get_by_role("button", name="Consultar").first.click()
        time.sleep(5); shot("02-consulta-de-via")
        go("Proteção de Recapes"); shot("03-protecao")
        go("Auditoria")
        page.get_by_label("ID do recape").fill(args.audit_id)
        page.keyboard.press("Enter")
        time.sleep(5); shot("04-auditoria")
        go("Qualidade"); shot("05-qualidade")
        go("Pipeline"); shot("06-pipeline")
        browser.close()


if __name__ == "__main__":
    main()
