SET ROLE invoice_owner;
SET search_path = invoicing;

CREATE FUNCTION record_change() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog
AS $$
DECLARE
	left_out text[] := coalesce(TG_ARGV, '{}');
BEGIN
	INSERT INTO invoicing.history (who, table_name, record_id, old_value, new_value)
	VALUES (
		current_setting('invoicing.caller', true),
		TG_TABLE_NAME,
		NEW.id,
		to_jsonb(OLD) - left_out,
		to_jsonb(NEW) - left_out
	);
	RETURN NULL;
END
$$;

CREATE TRIGGER record_change AFTER INSERT OR UPDATE ON suppliers
	FOR EACH ROW EXECUTE FUNCTION record_change();
CREATE TRIGGER record_change AFTER INSERT OR UPDATE ON purchase_orders
	FOR EACH ROW EXECUTE FUNCTION record_change('version_raised_in');
CREATE TRIGGER record_change AFTER INSERT OR UPDATE ON purchase_order_lines
	FOR EACH ROW EXECUTE FUNCTION record_change();
CREATE TRIGGER record_change AFTER INSERT OR UPDATE ON emails
	FOR EACH ROW EXECUTE FUNCTION record_change();
CREATE TRIGGER record_change AFTER INSERT OR UPDATE ON documents
	FOR EACH ROW EXECUTE FUNCTION record_change('content');
CREATE TRIGGER record_change AFTER INSERT OR UPDATE ON attachments
	FOR EACH ROW EXECUTE FUNCTION record_change();
CREATE TRIGGER record_change AFTER INSERT OR UPDATE ON invoices
	FOR EACH ROW EXECUTE FUNCTION record_change();
CREATE TRIGGER record_change AFTER INSERT OR UPDATE ON value_sources
	FOR EACH ROW EXECUTE FUNCTION record_change();
CREATE TRIGGER record_change AFTER INSERT OR UPDATE ON matchings
	FOR EACH ROW EXECUTE FUNCTION record_change();
CREATE TRIGGER record_change AFTER INSERT OR UPDATE ON purchase_order_line_uses
	FOR EACH ROW EXECUTE FUNCTION record_change();
CREATE TRIGGER record_change AFTER INSERT OR UPDATE ON approvals
	FOR EACH ROW EXECUTE FUNCTION record_change();
CREATE TRIGGER record_change AFTER INSERT OR UPDATE ON exports
	FOR EACH ROW EXECUTE FUNCTION record_change();

CREATE FUNCTION raise_version() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog
AS $$
BEGIN
	NEW.version := OLD.version + 1;
	RETURN NEW;
END
$$;

CREATE TRIGGER raise_version BEFORE UPDATE ON suppliers
	FOR EACH ROW EXECUTE FUNCTION raise_version();
CREATE TRIGGER raise_version BEFORE UPDATE ON invoices
	FOR EACH ROW EXECUTE FUNCTION raise_version();

CREATE FUNCTION raise_order_version() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog
AS $$
BEGIN
	NEW.version := OLD.version + 1;
	NEW.version_raised_in := pg_current_xact_id();
	RETURN NEW;
END
$$;

CREATE TRIGGER raise_order_version BEFORE UPDATE ON purchase_orders
	FOR EACH ROW EXECUTE FUNCTION raise_order_version();

CREATE FUNCTION raise_order_version_once() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog
AS $$
BEGIN
	UPDATE invoicing.purchase_orders SET version = version + 1
	WHERE id IN (SELECT purchase_order_id FROM changed_lines)
		AND version_raised_in <> pg_current_xact_id();
	RETURN NULL;
END
$$;

CREATE TRIGGER raise_order_version_for_new_lines AFTER INSERT ON purchase_order_lines
	REFERENCING NEW TABLE AS changed_lines
	FOR EACH STATEMENT EXECUTE FUNCTION raise_order_version_once();
CREATE TRIGGER raise_order_version_for_changed_lines AFTER UPDATE ON purchase_order_lines
	REFERENCING NEW TABLE AS changed_lines
	FOR EACH STATEMENT EXECUTE FUNCTION raise_order_version_once();

CREATE FUNCTION check_state_change() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, invoicing
AS $$
BEGIN
	IF (OLD.state, NEW.state) NOT IN (
		('received', 'read'),
		('received', 'waiting_for_person'),
		('received', 'failed'),
		('read', 'waiting_for_person'),
		('read', 'approved'),
		('read', 'failed'),
		('waiting_for_person', 'read'),
		('waiting_for_person', 'approved'),
		('waiting_for_person', 'rejected'),
		('failed', 'received')
	) THEN
		RAISE EXCEPTION 'an invoice cannot go from % to %', OLD.state, NEW.state
			USING ERRCODE = 'check_violation';
	END IF;
	RETURN NEW;
END
$$;

CREATE TRIGGER check_state_change BEFORE UPDATE OF state ON invoices
	FOR EACH ROW EXECUTE FUNCTION check_state_change();

CREATE FUNCTION refuse_new_values() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog
AS $$
BEGIN
	RAISE EXCEPTION 'the values and the supplier of an invoice that is % cannot change', OLD.state
		USING ERRCODE = 'check_violation';
END
$$;

CREATE TRIGGER keep_decided_values BEFORE UPDATE ON invoices
	FOR EACH ROW WHEN (
		OLD.state IN ('approved', 'rejected')
		AND (OLD.read_values, OLD.supplier_id) IS DISTINCT FROM (NEW.read_values, NEW.supplier_id)
	)
	EXECUTE FUNCTION refuse_new_values();

CREATE FUNCTION export_approved() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog
AS $$
BEGIN
	INSERT INTO invoicing.exports (invoice_id, content)
	SELECT NEW.id, NEW.read_values - ARRAY['bank_accounts', 'document_faults', 'not_read']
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

CREATE TRIGGER export_approved AFTER UPDATE OF state ON invoices
	FOR EACH ROW WHEN (OLD.state <> 'approved' AND NEW.state = 'approved')
	EXECUTE FUNCTION export_approved();
