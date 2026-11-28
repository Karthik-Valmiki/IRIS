from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import (
    BarcodeRegistry,
    ProductCategory,
    Role,
    Rule,
    RuleApplicability,
    RuleSet,
    RuleVersion,
    User,
)
from app.services.rule_compiler import compile_yaml_rules


DEFAULT_CATEGORIES = [
    ("FOOD_BEVERAGE_PACKAGED", "Packaged Food & Beverage", "Pre-packaged food and beverages under FSSAI/LMPC"),
    ("COSMETICS", "Cosmetics & Personal Care", "Shampoos, lotions, serums, and personal care commodities"),
    ("ELECTRONICS", "Electronics & Appliances", "Consumer electronics and electrical appliances"),
    ("GENERAL_PREPACKAGED", "General Pre-Packaged Goods", "General pre-packaged retail commodities"),
]

DEFAULT_BARCODES = [
    ("8901030895528", "Herbal Care Shampoo 500ml", "HerbalCare", "COSMETICS"),
    ("8901063012345", "Classic Salted Chips 150g", "CrunchCo", "FOOD_BEVERAGE_PACKAGED"),
    ("8904001234567", "Smart LED Bulb 9W", "LumiTech", "ELECTRONICS"),
]


def seed_database(db: Session) -> None:
    # 1. Roles
    role_map: dict[str, Role] = {}
    for role_name, desc in [("ADMIN", "System administrator"), ("OFFICER", "LMPC enforcement officer")]:
        role = db.query(Role).filter(Role.name == role_name).first()
        if not role:
            role = Role(name=role_name, description=desc)
            db.add(role)
            db.flush()
        role_map[role_name] = role

    # 2. Default Users
    default_users = [
        ("admin@iris.gov.in", "IRIS Administrator", "Admin@123", "ADMIN"),
        ("officer@iris.gov.in", "LMPC Field Officer", "Officer@123", "OFFICER"),
    ]
    for email, full_name, password, role_name in default_users:
        user = db.query(User).filter(User.email == email).first()
        if not user:
            user = User(
                email=email,
                full_name=full_name,
                hashed_password=hash_password(password),
                role_id=role_map[role_name].id,
                is_active=True,
            )
            db.add(user)
    db.flush()

    # 3. Product Categories
    for code, name, desc in DEFAULT_CATEGORIES:
        cat = db.query(ProductCategory).filter(ProductCategory.id == code).first()
        if not cat:
            db.add(ProductCategory(id=code, code=code, name=name, description=desc))
    db.flush()

    # 4. Barcode Registry
    for gtin, pname, brand, cat_id in DEFAULT_BARCODES:
        existing = db.query(BarcodeRegistry).filter(BarcodeRegistry.gtin == gtin).first()
        if not existing:
            db.add(BarcodeRegistry(gtin=gtin, product_name=pname, brand=brand, category_id=cat_id))
    db.flush()

    # 5. Default LMPC Rule Set from /rules/lmpc_standard_v1.yaml
    candidates = [
        Path("/app/rules/lmpc_standard_v1.yaml"),
        Path(__file__).resolve().parents[3] / "rules" / "lmpc_standard_v1.yaml",
    ]
    yaml_path = next((p for p in candidates if p.exists()), None)
    if yaml_path:
        yaml_text = yaml_path.read_text(encoding="utf-8")
        ast = compile_yaml_rules(yaml_text)
        rs_info = ast["rule_set"]
        rule_set = db.query(RuleSet).filter(RuleSet.code == rs_info["code"]).first()
        if not rule_set:
            rule_set = RuleSet(
                code=rs_info["code"],
                name=rs_info["name"],
                description=rs_info.get("description"),
            )
            db.add(rule_set)
            db.flush()

        for cat_code in rs_info.get("categories", []):
            app_exists = (
                db.query(RuleApplicability)
                .filter(
                    RuleApplicability.rule_set_id == rule_set.id,
                    RuleApplicability.category_id == cat_code,
                )
                .first()
            )
            if not app_exists:
                db.add(RuleApplicability(rule_set_id=rule_set.id, category_id=cat_code, priority=100))

        rv = (
            db.query(RuleVersion)
            .filter(RuleVersion.rule_set_id == rule_set.id, RuleVersion.version == ast["version"])
            .first()
        )
        if not rv:
            rv = RuleVersion(
                rule_set_id=rule_set.id,
                version=ast["version"],
                effective_from=date.fromisoformat(ast["effective_from"]),
                effective_to=date.fromisoformat(ast["effective_to"]) if ast["effective_to"] else None,
                compiled_ast=ast,
                yaml_source=yaml_text,
                is_active=True,
            )
            db.add(rv)
            db.flush()
            for node in ast["nodes"]:
                db.add(
                    Rule(
                        rule_version_id=rv.id,
                        rule_code=node["rule_code"],
                        field_name=node["field_name"],
                        primitive=node["primitive"],
                        severity=node["severity"],
                        constraint_json=node["constraint"],
                        description=node.get("description"),
                    )
                )

    db.commit()


if __name__ == "__main__":
    with SessionLocal() as session:
        seed_database(session)
    print("Seed completed successfully.")
