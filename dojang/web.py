"""Local Flask UI for Dojang (demo-grade: signs with the local keystore)."""

from __future__ import annotations

from flask import Flask, jsonify, redirect, render_template, request, url_for

from .config import explorer_account, explorer_tx
from .horizon import HorizonError
from .service import Dojang, DojangError


def create_app(dj: Dojang) -> Flask:
    app = Flask(__name__)
    app.config["DOJANG"] = dj

    def ctx(**extra):
        s = dj.settings
        base = {
            "explorer_tx": lambda h: explorer_tx(s, h),
            "explorer_account": lambda a: explorer_account(s, a),
            "horizon": s.horizon_url,
        }
        base.update(extra)
        return base

    @app.get("/")
    def index():
        contracts = dj.store.all()
        return render_template("index.html", contracts=contracts, **ctx())

    @app.get("/contract/<contract_id>")
    def contract_page(contract_id: str):
        try:
            info = dj.live_status(contract_id)
        except (KeyError, DojangError) as exc:
            return render_template("error.html", message=str(exc), **ctx()), 404
        return render_template(
            "contract.html",
            info=info,
            c=info["contract"],
            msg=request.args.get("msg"),
            err=request.args.get("err"),
            **ctx(),
        )

    @app.post("/contract/<contract_id>/fund")
    def fund(contract_id: str):
        return _act(lambda: dj.fund_contract(contract_id), "Escrow funded and locked (2-of-3). Pre-signed refund stored.")

    @app.post("/contract/<contract_id>/release")
    def release(contract_id: str):
        by = request.form.get("by", "client")
        return _act(lambda: dj.release(contract_id, by=by), f"Released to freelancer (approved by {by}).")

    @app.post("/contract/<contract_id>/refund")
    def refund(contract_id: str):
        if request.form.get("disputed") == "1":
            return _act(lambda: dj.refund_disputed(contract_id), "Refunded early by client + arbiter.")
        return _act(lambda: dj.refund_prepaid(contract_id), "Pre-signed refund submitted.")

    @app.post("/contract/<contract_id>/record")
    def record(contract_id: str):
        return _act(lambda: dj.record_work(contract_id), "Work record written to the freelancer's account.")

    @app.get("/verify")
    def verify_form():
        return render_template("verify.html", result=None, address="", **ctx())

    @app.get("/verify/<address>")
    def verify(address: str):
        try:
            result = dj.verify_address(address)
            error = None
        except (DojangError, HorizonError) as exc:
            result, error = None, str(exc)
        return render_template("verify.html", result=result, address=address, error=error, **ctx())

    # --- JSON API ---------------------------------------------------------
    @app.get("/api/contracts")
    def api_contracts():
        return jsonify([c.to_dict() for c in dj.store.all()])

    @app.get("/api/contract/<contract_id>")
    def api_contract(contract_id: str):
        try:
            return jsonify(dj.live_status(contract_id))
        except (KeyError, DojangError) as exc:
            return jsonify({"error": str(exc)}), 404

    @app.get("/api/verify/<address>")
    def api_verify(address: str):
        try:
            return jsonify(dj.verify_address(address))
        except (DojangError, HorizonError) as exc:
            return jsonify({"error": str(exc)}), 400

    def _act(action, ok_msg: str):
        try:
            contract = action()
            return redirect(url_for("contract_page", contract_id=contract.id, msg=ok_msg))
        except (DojangError, HorizonError, KeyError) as exc:
            cid = request.path.split("/")[2]
            return redirect(url_for("contract_page", contract_id=cid, err=str(exc)))

    return app
