\getenv core_service_password CORE_SERVICE_PASSWORD

CREATE ROLE invoice_owner;
CREATE ROLE core_service LOGIN PASSWORD :'core_service_password';

REVOKE ALL ON DATABASE postgres, template1, invoice_approval FROM PUBLIC;
GRANT CONNECT ON DATABASE invoice_approval TO core_service;
ALTER ROLE core_service SET search_path = invoicing;

DROP SCHEMA public;
CREATE SCHEMA invoicing AUTHORIZATION invoice_owner;
GRANT USAGE ON SCHEMA invoicing TO core_service;

ALTER DEFAULT PRIVILEGES FOR ROLE invoice_owner REVOKE EXECUTE ON ROUTINES FROM PUBLIC;
