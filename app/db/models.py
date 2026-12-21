from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.db.connection import Base


def utcnow():
    return datetime.now(timezone.utc)


class Shipment(Base):
    __tablename__ = "shipments"

    awb = Column(String(64), primary_key=True, index=True)
    ndr_id = Column(String(64), nullable=True, index=True)
    brand = Column(String(128), nullable=True, index=True)
    reason_code = Column(String(64), nullable=False, index=True)
    courier_remark = Column(Text, nullable=True)
    attempt_no = Column(Integer, default=1)
    attempted_at = Column(String(64), nullable=True)
    payment_mode = Column(String(32), default="COD")
    cod_amount = Column(Float, default=0.0)

    customer_name = Column(String(128), nullable=True)
    customer_phone = Column(String(32), nullable=True)
    preferred_language = Column(String(32), nullable=True)

    address_line1 = Column(Text, nullable=True)
    address_landmark = Column(Text, nullable=True)
    address_city = Column(String(128), nullable=True)
    address_pincode = Column(String(16), nullable=True)

    status = Column(String(32), default="open", index=True)
    outcome = Column(String(64), nullable=True, index=True)
    opted_out = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    conversations = relationship("Conversation", back_populates="shipment")
    timeline_events = relationship("TimelineEvent", back_populates="shipment", order_by="TimelineEvent.id")


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(String(64), primary_key=True, index=True)
    awb = Column(String(64), ForeignKey("shipments.awb"), nullable=False, index=True)
    source = Column(String(32), default="web")
    tms_api_key = Column(String(256), nullable=True)

    language = Column(String(32), default="en")
    state = Column(String(64), default="awaiting_response")
    pending_action_json = Column(Text, nullable=True)
    final_action = Column(String(64), nullable=True)

    human_takeover = Column(Boolean, default=False)
    reminder_sent = Column(Boolean, default=False)
    abuse_strikes = Column(Integer, default=0)
    turn_count = Column(Integer, default=0)

    llm_input_tokens = Column(Integer, default=0)
    llm_output_tokens = Column(Integer, default=0)
    estimated_cost_inr = Column(Float, default=0.0)

    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    shipment = relationship("Shipment", back_populates="conversations")
    messages = relationship("Message", back_populates="conversation", order_by="Message.id")


class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(String(64), ForeignKey("conversations.id"), nullable=False, index=True)
    role = Column(String(16), nullable=False)
    text = Column(Text, nullable=False)
    masked_text = Column(Text, nullable=True)
    language = Column(String(32), nullable=True)
    metadata_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    conversation = relationship("Conversation", back_populates="messages")


class TimelineEvent(Base):
    __tablename__ = "timeline_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    awb = Column(String(64), ForeignKey("shipments.awb"), nullable=False, index=True)
    event_type = Column(String(64), nullable=False, index=True)
    summary = Column(Text, nullable=False)
    payload_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    shipment = relationship("Shipment", back_populates="timeline_events")


class WritebackLog(Base):
    __tablename__ = "writeback_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    awb = Column(String(64), ForeignKey("shipments.awb"), nullable=False, index=True)
    idempotency_key = Column(String(128), unique=True, nullable=False, index=True)
    action = Column(String(64), nullable=False)
    payload_json = Column(Text, nullable=False)
    status = Column(String(32), default="pending")
    response_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
