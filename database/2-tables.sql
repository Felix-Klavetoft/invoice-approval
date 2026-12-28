SET ROLE invoice_owner;
SET search_path = invoicing;

CREATE TABLE suppliers (
	id uuid PRIMARY KEY DEFAULT uuidv7(),
	version integer NOT NULL DEFAULT 1,
	supplier_number text NOT NULL UNIQUE,
	name text NOT NULL,
	bank_account text NOT NULL
);

CREATE TABLE purchase_orders (
	id uuid PRIMARY KEY DEFAULT uuidv7(),
	version integer NOT NULL DEFAULT 1,
	order_number text NOT NULL UNIQUE,
	supplier_id uuid NOT NULL REFERENCES suppliers,
	currency text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
	responsible uuid,
	version_raised_in xid8 NOT NULL DEFAULT pg_current_xact_id()
);

CREATE TABLE purchase_order_lines (
	id uuid PRIMARY KEY DEFAULT uuidv7(),
	purchase_order_id uuid NOT NULL REFERENCES purchase_orders,
	line_number integer NOT NULL CHECK (line_number > 0),
	description text NOT NULL,
	quantity numeric NOT NULL CHECK (quantity >= 0 AND quantity < 1e12),
	unit_price numeric NOT NULL CHECK (unit_price >= 0 AND unit_price < 1e12),
	UNIQUE (purchase_order_id, line_number)
);

CREATE TABLE emails (
	id uuid PRIMARY KEY DEFAULT uuidv7(),
	message_id text NOT NULL UNIQUE,
	sender text NOT NULL,
	subject text NOT NULL,
	content_hash bytea NOT NULL,
	received_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE documents (
	id uuid PRIMARY KEY DEFAULT uuidv7(),
	content bytea NOT NULL,
	content_hash bytea GENERATED ALWAYS AS (sha256(content)) STORED UNIQUE
);

CREATE TABLE attachments (
	id uuid PRIMARY KEY DEFAULT uuidv7(),
	email_id uuid NOT NULL REFERENCES emails,
	place_in_email integer NOT NULL CHECK (place_in_email > 0),
	id_in_email text NOT NULL,
	file_name text NOT NULL,
	document_id uuid REFERENCES documents,
	not_accepted_because text,
	UNIQUE (email_id, place_in_email),
	CHECK (num_nonnulls(document_id, not_accepted_because) = 1)
);

CREATE FUNCTION cleaned(written text) RETURNS text
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
RETURN regexp_replace(
	casefold(normalize(written, NFKC) COLLATE pg_unicode_fast), '[^[:alnum:]]', '', 'g'
);

CREATE TYPE invoice_state AS ENUM (
	'received', 'read', 'waiting_for_person', 'approved', 'rejected', 'failed'
);

CREATE TABLE invoices (
	id uuid PRIMARY KEY DEFAULT uuidv7(),
	version integer NOT NULL DEFAULT 1,
	document_id uuid NOT NULL REFERENCES documents,
	place_in_document integer NOT NULL DEFAULT 1 CHECK (place_in_document > 0),
	state invoice_state NOT NULL DEFAULT 'received',
	responsible uuid,
	read_values jsonb,
	supplier_id uuid REFERENCES suppliers,
	rejected_because text,
	UNIQUE (document_id, place_in_document),
	CONSTRAINT rejected_with_a_reason CHECK (
		(state = 'rejected') = (rejected_because IS NOT NULL)
	),
	CONSTRAINT approved_with_supplier_and_number CHECK (
		state <> 'approved'
		OR supplier_id IS NOT NULL
		AND coalesce(cleaned(read_values ->> 'invoice_number'), '') <> ''
	)
);

CREATE INDEX same_number ON invoices (supplier_id, cleaned(read_values ->> 'invoice_number'));
CREATE UNIQUE INDEX approved_once ON invoices
	(supplier_id, cleaned(read_values ->> 'invoice_number')) WHERE state = 'approved';

CREATE TABLE value_sources (
	id uuid PRIMARY KEY DEFAULT uuidv7(),
	invoice_id uuid NOT NULL REFERENCES invoices,
	invoice_version integer NOT NULL,
	sources jsonb NOT NULL,
	UNIQUE (invoice_id, invoice_version)
);

CREATE TABLE reading_turns (
	invoice_id uuid PRIMARY KEY REFERENCES invoices,
	tries integer NOT NULL CHECK (tries >= 0),
	not_before timestamptz NOT NULL
);

CREATE TABLE matchings (
	id uuid PRIMARY KEY DEFAULT uuidv7(),
	invoice_id uuid NOT NULL REFERENCES invoices,
	invoice_version integer NOT NULL,
	purchase_order_id uuid REFERENCES purchase_orders,
	purchase_order_version integer,
	supplier_id uuid REFERENCES suppliers,
	supplier_version integer,
	rules_version integer NOT NULL,
	reasons text[] NOT NULL,
	picked_for_check boolean NOT NULL,
	UNIQUE (invoice_id, invoice_version),
	CHECK (num_nulls(purchase_order_id, purchase_order_version) <> 1),
	CHECK (num_nulls(supplier_id, supplier_version) <> 1),
	CHECK (reasons <> '{}' OR num_nulls(purchase_order_id, supplier_id) = 0),
	CHECK (reasons = '{}' OR NOT picked_for_check)
);

CREATE TABLE purchase_order_line_uses (
	id uuid PRIMARY KEY DEFAULT uuidv7(),
	purchase_order_line_id uuid NOT NULL REFERENCES purchase_order_lines,
	invoice_id uuid NOT NULL REFERENCES invoices,
	quantity numeric NOT NULL CHECK (quantity > 0),
	UNIQUE (purchase_order_line_id, invoice_id)
);

CREATE TABLE approvals (
	id uuid PRIMARY KEY DEFAULT uuidv7(),
	who text NOT NULL DEFAULT current_setting('invoicing.caller') CHECK (who <> ''),
	invoice_id uuid NOT NULL REFERENCES invoices,
	invoice_version integer NOT NULL,
	purchase_order_id uuid NOT NULL REFERENCES purchase_orders,
	purchase_order_version integer NOT NULL,
	supplier_id uuid NOT NULL REFERENCES suppliers,
	supplier_version integer NOT NULL,
	rules_version integer NOT NULL,
	accepted_reasons text[] NOT NULL,
	CONSTRAINT approved_once_by_each_person UNIQUE (
		invoice_id, invoice_version, purchase_order_version, supplier_version,
		rules_version, accepted_reasons, who
	)
);

CREATE TABLE exports (
	id uuid PRIMARY KEY DEFAULT uuidv7(),
	invoice_id uuid NOT NULL UNIQUE REFERENCES invoices,
	content jsonb NOT NULL,
	written_at timestamptz
);

CREATE TABLE history (
	id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
	changed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
	who text NOT NULL CHECK (who <> ''),
	table_name text NOT NULL,
	record_id uuid NOT NULL,
	old_value jsonb,
	new_value jsonb NOT NULL
);

CREATE INDEX ON history (table_name, record_id, id);
