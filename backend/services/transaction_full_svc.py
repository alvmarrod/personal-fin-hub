from db import queries
from db.connection import get_db
from models import (
    FullTransactionCreate,
    FullTransactionResponse,
    TransactionFeeCreate,
    TransactionTaxCreate,
)
from services.transaction_fee_svc import create as create_fee
from services.transaction_svc import FKNotFound, reconcile_after_fee_change
from services.transaction_svc import create as create_transaction
from services.transaction_svc import update as update_transaction
from services.transaction_tax_svc import create as create_tax


class FullTransactionError(Exception):
    pass


def create(body: FullTransactionCreate) -> FullTransactionResponse:
    conn = get_db()
    try:
        tx = create_transaction(body.transaction, conn=conn)
        fees = [
            create_fee(
                TransactionFeeCreate(
                    transaction_id=tx.id,
                    broker_fee_definition_id=f.broker_fee_definition_id,
                    fee_type=f.fee_type,
                    nature=f.nature,
                    fixed_amount=f.fixed_amount,
                    percentage=f.percentage,
                    currency=f.currency,
                ),
                conn=conn,
            )
            for f in body.fees
        ]
        taxes = [
            create_tax(
                TransactionTaxCreate(
                    transaction_id=tx.id,
                    tax_definition_id=t.tax_definition_id,
                    country_code=t.country_code,
                    tax_rate=t.tax_rate,
                    tax_amount=t.tax_amount,
                    currency=t.currency,
                ),
                conn=conn,
            )
            for t in body.taxes
        ]
        conn.commit()
        return FullTransactionResponse(transaction=tx, fees=fees, taxes=taxes)
    except FKNotFound:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise


def update_full(tx_id: int, body: FullTransactionCreate) -> FullTransactionResponse:
    conn = get_db()
    try:
        tx = update_transaction(tx_id, body.transaction, conn=conn)
        queries.delete_fees_by_transaction(conn, tx_id)
        queries.delete_taxes_by_transaction(conn, tx_id)
        fees = [
            create_fee(
                TransactionFeeCreate(
                    transaction_id=tx.id,
                    broker_fee_definition_id=f.broker_fee_definition_id,
                    fee_type=f.fee_type,
                    nature=f.nature,
                    fixed_amount=f.fixed_amount,
                    percentage=f.percentage,
                    currency=f.currency,
                ),
                conn=conn,
            )
            for f in body.fees
        ]
        taxes = [
            create_tax(
                TransactionTaxCreate(
                    transaction_id=tx.id,
                    tax_definition_id=t.tax_definition_id,
                    country_code=t.country_code,
                    tax_rate=t.tax_rate,
                    tax_amount=t.tax_amount,
                    currency=t.currency,
                ),
                conn=conn,
            )
            for t in body.taxes
        ]
        reconcile_after_fee_change(conn, tx.id)
        conn.commit()
        return FullTransactionResponse(transaction=tx, fees=fees, taxes=taxes)
    except FKNotFound:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise
