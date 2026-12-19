import secrets
from datetime import date, timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.company_modules import DEFAULT_NFE_CONFIG, save_company_config
from app.models import Automation, Company, Document, Process, Subscription, User
from app.security import hash_password
from app.storage import company_dir

DEMO_USER_EMAIL = "demo@smartflow.exemplo"
DEMO_COMPANY_NAME = "Horizonte Soluções (Demo)"

DEMO_XML_VALID = """<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">
  <NFe>
    <infNFe Id="NFe35261222333444000181550010000004381000004381" versao="4.00">
      <ide>
        <nNF>000438</nNF>
        <serie>1</serie>
        <dhEmi>2026-12-10T10:15:00-03:00</dhEmi>
        <natOp>Venda de mercadoria</natOp>
      </ide>
      <emit>
        <CNPJ>22333444000181</CNPJ>
        <xNome>Aurora Equipamentos Ficticios Ltda</xNome>
        <enderEmit><UF>SP</UF></enderEmit>
      </emit>
      <dest>
        <CNPJ>11222333000181</CNPJ>
        <xNome>Horizonte Solucoes Comerciais Ltda</xNome>
      </dest>
      <det nItem="1">
        <prod>
          <cProd>EQP-1001</cProd>
          <xProd>Modulo Compressor Industrial Ficticio</xProd>
          <NCM>84189900</NCM>
          <CFOP>5949</CFOP>
          <qCom>2.0000</qCom>
          <vUnCom>500.00</vUnCom>
          <vProd>1000.00</vProd>
        </prod>
        <imposto>
          <ICMS><ICMSSN900><orig>0</orig><CSOSN>900</CSOSN></ICMSSN900></ICMS>
        </imposto>
      </det>
      <total>
        <ICMSTot>
          <vBC>1000.00</vBC>
          <vICMS>180.00</vICMS>
          <vProd>1000.00</vProd>
          <vFrete>0.00</vFrete>
          <vSeg>0.00</vSeg>
          <vDesc>0.00</vDesc>
          <vIPI>150.00</vIPI>
          <vOutro>0.00</vOutro>
          <vNF>1150.00</vNF>
        </ICMSTot>
      </total>
      <transp>
        <modFrete>1</modFrete>
        <transporta>
          <CNPJ>33444555000181</CNPJ>
          <xNome>Rota Brasil Logistica Ficticia</xNome>
        </transporta>
        <vol>
          <qVol>2</qVol>
          <pesoL>18.500</pesoL>
          <pesoB>20.000</pesoB>
        </vol>
      </transp>
      <infAdic>
        <infCpl>DOCUMENTO FICTICIO PARA DEMONSTRACAO - SEM VALOR FISCAL.</infCpl>
      </infAdic>
    </infNFe>
  </NFe>
</nfeProc>
"""

DEMO_XML_INVALID = """<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">
  <NFe>
    <infNFe Id="NFe35261244555666000181550010000004391000004392" versao="4.00">
      <ide>
        <nNF>000439</nNF>
        <serie>1</serie>
        <dhEmi>2026-12-11T14:30:00-03:00</dhEmi>
        <natOp>Venda de mercadoria</natOp>
      </ide>
      <emit>
        <CNPJ>44555666000181</CNPJ>
        <xNome>Norte Componentes Ficticios S.A.</xNome>
        <enderEmit><UF>SP</UF></enderEmit>
      </emit>
      <dest>
        <CNPJ>11222333000181</CNPJ>
        <xNome>Horizonte Solucoes Comerciais Ltda</xNome>
      </dest>
      <det nItem="1">
        <prod>
          <cProd>EQP-2040</cProd>
          <xProd>Painel Controlador Digital Ficticio</xProd>
          <NCM>99999999</NCM>
          <CFOP>5949</CFOP>
          <qCom>4.0000</qCom>
          <vUnCom>250.00</vUnCom>
          <vProd>1000.00</vProd>
        </prod>
        <imposto>
          <ICMS><ICMSSN900><orig>0</orig><CSOSN>900</CSOSN></ICMSSN900></ICMS>
        </imposto>
      </det>
      <total>
        <ICMSTot>
          <vBC>1000.00</vBC>
          <vICMS>180.00</vICMS>
          <vProd>1000.00</vProd>
          <vFrete>0.00</vFrete>
          <vSeg>0.00</vSeg>
          <vDesc>0.00</vDesc>
          <vIPI>0.00</vIPI>
          <vOutro>0.00</vOutro>
          <vNF>1000.00</vNF>
        </ICMSTot>
      </total>
      <transp>
        <modFrete>0</modFrete>
        <transporta>
          <CNPJ>33444555000181</CNPJ>
          <xNome>Rota Brasil Logistica Ficticia</xNome>
        </transporta>
        <vol>
          <qVol>1</qVol>
          <pesoL>6.000</pesoL>
          <pesoB>6.800</pesoB>
        </vol>
      </transp>
      <infAdic>
        <infCpl>DOCUMENTO FICTICIO COM DIVERGENCIAS PARA DEMONSTRACAO.</infCpl>
      </infAdic>
    </infNFe>
  </NFe>
</nfeProc>
"""


def is_demo_user(user: User) -> bool:
    return (user.email or "").lower().strip() == DEMO_USER_EMAIL


def _seed_demo_documents(db: Session, company_id: int, user_id: int) -> None:
    existing = set(
        db.scalars(select(Document.original_name).where(Document.company_id == company_id)).all()
    )
    doc_dir = company_dir(company_id, "documents")
    samples = [
        ("NF-e 000438 - Exemplo Valida.xml", DEMO_XML_VALID),
        ("NF-e 000439 - Exemplo Divergente.xml", DEMO_XML_INVALID),
    ]
    for orig_name, xml_body in samples:
        if orig_name in existing:
            continue
        raw_bytes = xml_body.encode("utf-8")
        stored_name = f"demo_{secrets.token_hex(8)}.xml"
        (doc_dir / stored_name).write_bytes(raw_bytes)
        db.add(
            Document(
                company_id=company_id,
                uploaded_by=user_id,
                original_name=orig_name,
                stored_name=stored_name,
                content_type="application/xml",
                size_bytes=len(raw_bytes),
                extracted_text=xml_body,
                analysis={"kind": "xml", "source": "demo_seed"},
            )
        )


def ensure_demo_workspace(db: Session) -> User:
    """Retorna (ou cria) a empresa isolada de demonstração com dados 100% fictícios."""
    from app.pickups import seed_demo_pickups

    user = db.scalar(select(User).where(User.email == DEMO_USER_EMAIL))
    if user:
        _seed_demo_documents(db, user.company_id, user.id)
        save_company_config(db, user.company_id, enabled_modules={"carrier_pickups": True})
        seed_demo_pickups(db, user.company_id)
        db.commit()
        db.refresh(user)
        return user

    company = Company(
        name=DEMO_COMPANY_NAME,
        subscription=Subscription(plan="pro", status="active"),
    )
    user = User(
        name="Visitante Demo",
        email=DEMO_USER_EMAIL,
        password_hash=hash_password(secrets.token_urlsafe(32)),
        role="admin",
    )
    company.users.append(user)
    db.add(company)
    db.flush()

    demo_nfe_cfg = {
        **DEFAULT_NFE_CONFIG,
        "recipient_cnpj": "11222333000181",
        "allowed_ncms": ["84189900"],
        "allowed_csts": ["0102", "0400", "0900"],
        "ipi_rate": 15.0,
        "icms_sp_rate": 18.0,
        "icms_other_rate": 12.0,
        "require_fob": True,
        "require_volumes_weight": True,
        "partner_label": "fornecedor",
        "validator_title": "Validador de NF-e",
        "workbook_label": "Planilha de controle",
        "custom_instructions": (
            "Ambiente demonstrativo (dados 100% fictícios): teste a validação individual ou em lote "
            "com os XMLs de exemplo já carregados."
        ),
    }
    save_company_config(db, company.id, enabled_modules={"nfe_validator": True, "carrier_pickups": True}, nfe_config=demo_nfe_cfg)
    seed_demo_pickups(db, company.id)

    today = date.today()
    db.add_all(
        [
            Process(
                company_id=company.id,
                title="Conferência mensal de notas fiscais de fornecedores",
                description="Validar lote de XMLs recebidos no período e emitir parecer de liberação.",
                status="in_progress",
                priority="high",
                owner_id=user.id,
                due_date=today + timedelta(days=3),
            ),
            Process(
                company_id=company.id,
                title="Integração de anexos do Outlook com OCR automático",
                description="Ativar webhook do Power Automate para leitura automática de PDFs e XMLs.",
                status="todo",
                priority="medium",
                owner_id=user.id,
                due_date=today + timedelta(days=7),
            ),
            Process(
                company_id=company.id,
                title="Revisão de indicadores operacionais da semana",
                description="Exportar relatório consolidado em CSV para reunião de gestão.",
                status="done",
                priority="low",
                owner_id=user.id,
                due_date=today - timedelta(days=1),
            ),
        ]
    )
    db.add(
        Automation(
            company_id=company.id,
            name="Rotina diária de conferência fiscal",
            description="Registra o acompanhamento automático das notas recebidas.",
            trigger_type="manual",
            action_type="log",
            action_config={"message": "Verificação demonstrativa executada com sucesso."},
            minutes_saved=35,
            is_active=True,
        )
    )
    _seed_demo_documents(db, company.id, user.id)
    db.commit()
    db.refresh(user)
    return user
