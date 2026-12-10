"""Standalone payment promises; no links to accounting or party tables."""
from .__base import db, pk_model_now


class PaymentPromise(db.Model):
    __bind_key__ = 'tracking'
    __tablename__ = 'payment_promise'
    id = db.Column(db.Integer, primary_key=True)
    party_name = db.Column(db.String(160), nullable=False)
    party_type = db.Column(db.String(20), nullable=False)
    amount = db.Column(db.Numeric(16, 2), nullable=False)
    due_at = db.Column(db.DateTime, nullable=False, index=True)
    note = db.Column(db.String(500), nullable=False, default='')
    status = db.Column(db.String(20), nullable=False, default='PENDING', index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=pk_model_now)
    created_by = db.Column(db.String(80), nullable=False)
    completed_at = db.Column(db.DateTime)
    completed_by = db.Column(db.String(80))
    events = db.relationship('PaymentPromiseEvent', backref='promise', lazy='select',
                             order_by='PaymentPromiseEvent.id', cascade='all, delete-orphan')


class PaymentPromiseEvent(db.Model):
    __bind_key__ = 'tracking'
    __tablename__ = 'payment_promise_event'
    id = db.Column(db.Integer, primary_key=True)
    promise_id = db.Column(db.Integer, db.ForeignKey('payment_promise.id'), nullable=False, index=True)
    action = db.Column(db.String(30), nullable=False)
    detail = db.Column(db.String(500), nullable=False, default='')
    by_user = db.Column(db.String(80), nullable=False)
    at = db.Column(db.DateTime, nullable=False, default=pk_model_now)
