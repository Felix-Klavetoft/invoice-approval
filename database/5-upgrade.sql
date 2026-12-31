BEGIN;
SET LOCAL ROLE invoice_owner;
SET LOCAL search_path = invoicing;
SET LOCAL client_min_messages = warning;
SET LOCAL lock_timeout = '10s';

ALTER TABLE suppliers
	ADD COLUMN IF NOT EXISTS street text,
	ADD COLUMN IF NOT EXISTS town text,
	ADD COLUMN IF NOT EXISTS email text;

GRANT INSERT (street, town, email), UPDATE (street, town, email)
	ON suppliers TO core_service;

ALTER TABLE approvals
	ADD COLUMN IF NOT EXISTS accepted_texts text[],
	DROP CONSTRAINT IF EXISTS approved_once_by_each_person;

CREATE INDEX IF NOT EXISTS approvals_of_an_invoice ON approvals (invoice_id);

GRANT INSERT (accepted_texts) ON approvals TO core_service;

CREATE OR REPLACE TRIGGER raise_version BEFORE UPDATE ON suppliers
	FOR EACH ROW WHEN (
		(OLD.supplier_number, OLD.name, OLD.bank_account)
			IS DISTINCT FROM (NEW.supplier_number, NEW.name, NEW.bank_account)
	)
	EXECUTE FUNCTION raise_version();

CREATE OR REPLACE FUNCTION export_approved() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog
AS $$
BEGIN
	INSERT INTO invoicing.exports (invoice_id, content)
	SELECT NEW.id, NEW.read_values
		- ARRAY['bank_accounts', 'document_faults', 'not_read', 'other_texts']
		|| jsonb_build_object(
			'invoice_id', NEW.id,
			'supplier_number', supplier_number,
			'supplier', name,
			'bank_account', bank_account
		)
	FROM invoicing.suppliers WHERE id = NEW.supplier_id;
	RETURN NULL;
END
$$;

COMMIT;
