SET ROLE invoice_owner;
SET search_path = invoicing;

GRANT SELECT ON ALL TABLES IN SCHEMA invoicing TO core_service;

GRANT INSERT (supplier_number, name, bank_account), UPDATE (name, bank_account)
	ON suppliers TO core_service;
GRANT INSERT (order_number, supplier_id, currency, responsible),
	UPDATE (supplier_id, currency, responsible)
	ON purchase_orders TO core_service;
GRANT INSERT (purchase_order_id, line_number, description, quantity, unit_price),
	UPDATE (description, quantity, unit_price)
	ON purchase_order_lines TO core_service;
GRANT INSERT (message_id, sender, subject, content_hash) ON emails TO core_service;
GRANT INSERT (content) ON documents TO core_service;
GRANT INSERT (email_id, place_in_email, id_in_email, file_name, document_id, not_accepted_because)
	ON attachments TO core_service;
GRANT INSERT (document_id, place_in_document),
	UPDATE (state, responsible, read_values, supplier_id, rejected_because)
	ON invoices TO core_service;
GRANT INSERT (invoice_id, invoice_version, sources) ON value_sources TO core_service;
GRANT INSERT (invoice_id, tries, not_before), UPDATE (tries, not_before)
	ON reading_turns TO core_service;
GRANT INSERT (invoice_id, invoice_version, purchase_order_id, purchase_order_version,
		supplier_id, supplier_version, rules_version, reasons, picked_for_check)
	ON matchings TO core_service;
GRANT INSERT (purchase_order_line_id, invoice_id, quantity)
	ON purchase_order_line_uses TO core_service;
GRANT INSERT (invoice_id, invoice_version, purchase_order_id, purchase_order_version,
		supplier_id, supplier_version, rules_version, accepted_reasons)
	ON approvals TO core_service;
GRANT UPDATE (written_at) ON exports TO core_service;
GRANT EXECUTE ON FUNCTION cleaned TO core_service;
