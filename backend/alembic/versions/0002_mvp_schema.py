"""Complete single-store MVP physical schema; frozen PostgreSQL 15 DDL.

Revision ID: 0002_mvp_schema
Revises: 0001_create_tasks

Do not replace these statements with current application metadata. Existing
tasks are altered in place and retain all original IDs, content and statuses.
"""
from alembic import op

revision = "0002_mvp_schema"
down_revision = "0001_create_tasks"
branch_labels = None
depends_on = None

UPGRADE_SQL = ('\n'
 'CREATE TABLE tenants (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\tname VARCHAR(120) NOT NULL, \n'
 "\tstatus VARCHAR(32) DEFAULT 'ACTIVE' NOT NULL, \n"
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_tenants_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT ck_tenants_status CHECK ("status" IN (\'ACTIVE\', \'SUSPENDED\'))\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE users (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\tlogin_name VARCHAR(120) NOT NULL, \n'
 '\tdisplay_name VARCHAR(80) NOT NULL, \n'
 '\tpassword_hash TEXT NOT NULL, \n'
 "\tsystem_role VARCHAR(16) DEFAULT 'NONE' NOT NULL, \n"
 '\tstatus VARCHAR(16) NOT NULL, \n'
 '\tpassword_changed_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_users_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT uq_users_login_name UNIQUE (login_name), \n'
 '\tCONSTRAINT ck_users_system_role CHECK ("system_role" IN (\'NONE\', \'ADMIN\')), \n'
 '\tCONSTRAINT ck_users_status CHECK ("status" IN (\'ACTIVE\', \'DISABLED\')), \n'
 '\tCONSTRAINT ck_users_login_name_normalized CHECK (login_name = lower(login_name) AND '
 'length(trim(login_name)) > 0)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE stores (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tname VARCHAR(120) NOT NULL, \n'
 '\ttimezone VARCHAR(64) NOT NULL, \n'
 '\tstatus VARCHAR(16) NOT NULL, \n'
 '\tdefault_target_margin_bps INTEGER DEFAULT 4500 NOT NULL, \n'
 '\tdaily_model_budget_yuan NUMERIC(20, 8) DEFAULT 5 NOT NULL, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_stores_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT uq_stores_tenant_id UNIQUE (tenant_id, id), \n'
 '\tCONSTRAINT ck_stores_timezone CHECK ("timezone" IN (\'Asia/Shanghai\')), \n'
 '\tCONSTRAINT ck_stores_status CHECK ("status" IN (\'ACTIVE\', \'INACTIVE\')), \n'
 '\tCONSTRAINT ck_stores_margin CHECK (default_target_margin_bps BETWEEN 0 AND 9999), \n'
 '\tCONSTRAINT ck_stores_budget CHECK (daily_model_budget_yuan >= 0)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE memberships (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tuser_id UUID NOT NULL, \n'
 '\trole VARCHAR(16) NOT NULL, \n'
 '\tstatus VARCHAR(16) NOT NULL, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_memberships_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT uq_memberships_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_memberships_store_user UNIQUE (tenant_id, store_id, user_id), \n'
 '\tCONSTRAINT uq_memberships_store_user_id UNIQUE (tenant_id, store_id, user_id, id), \n'
 '\tCONSTRAINT ck_memberships_role CHECK ("role" IN (\'OWNER\')), \n'
 '\tCONSTRAINT ck_memberships_status CHECK ("status" IN (\'ACTIVE\', \'REVOKED\'))\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE auth_sessions (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\tuser_id UUID NOT NULL, \n'
 '\tprivilege_mode VARCHAR(16) NOT NULL, \n'
 '\ttenant_id UUID, \n'
 '\tstore_id UUID, \n'
 '\tmembership_id UUID, \n'
 '\ttoken_hash CHAR(64) NOT NULL, \n'
 '\tcsrf_hash CHAR(64) NOT NULL, \n'
 '\texpires_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\tlast_seen_at TIMESTAMP WITH TIME ZONE, \n'
 '\trevoked_at TIMESTAMP WITH TIME ZONE, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_auth_sessions_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT ck_auth_sessions_token_hash_sha256 CHECK (token_hash IS NULL OR token_hash ~ '
 "'^[0-9a-f]{64}$'), \n"
 '\tCONSTRAINT ck_auth_sessions_csrf_hash_sha256 CHECK (csrf_hash IS NULL OR csrf_hash ~ '
 "'^[0-9a-f]{64}$'), \n"
 '\tCONSTRAINT uq_auth_sessions_token_hash UNIQUE (token_hash), \n'
 '\tCONSTRAINT ck_auth_sessions_privilege_mode CHECK ("privilege_mode" IN (\'OWNER\', \'ADMIN\')), \n'
 "\tCONSTRAINT ck_auth_sessions_privilege_scope CHECK ((privilege_mode='OWNER' AND tenant_id IS NOT NULL AND "
 "store_id IS NOT NULL AND membership_id IS NOT NULL) OR (privilege_mode='ADMIN' AND tenant_id IS NULL AND "
 'store_id IS NULL AND membership_id IS NULL)), \n'
 '\tCONSTRAINT ck_auth_sessions_expires CHECK (expires_at > created_at)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE platform_connections (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tplatform VARCHAR(32) NOT NULL, \n'
 '\talias VARCHAR(120) NOT NULL, \n'
 '\tregistered_account_id VARCHAR(128), \n'
 '\tbound_poi_id VARCHAR(128), \n'
 '\torder_account_id VARCHAR(128), \n'
 '\trefund_account_id VARCHAR(128), \n'
 '\tbinding_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\tmode_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\tcredential_version VARCHAR(64), \n'
 '\tstatus VARCHAR(32) NOT NULL, \n'
 '\tactive_source_scope_id UUID, \n'
 '\tlast_successful_sync_at TIMESTAMP WITH TIME ZONE, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_platform_connections_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT uq_platform_connections_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT ck_platform_connections_platform CHECK ("platform" IN (\'DOUYIN_LIFE\')), \n'
 '\tCONSTRAINT ck_platform_connections_status CHECK ("status" IN (\'REGISTERED\', \'CHECKING\', '
 "'NEED_AUTH', 'PERMISSION_MISSING', 'UNSUPPORTED_ACCOUNT', 'CHECK_FAILED', 'READY', 'DEGRADED', "
 "'DISCONNECTED')), \n"
 '\tCONSTRAINT ck_platform_connections_versions CHECK (binding_version > 0 AND mode_version > 0), \n'
 '\tCONSTRAINT uq_platform_connections_store_platform UNIQUE (tenant_id, store_id, platform)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE source_scopes (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tconnection_id UUID NOT NULL, \n'
 '\tplatform VARCHAR(32) NOT NULL, \n'
 '\tprovider_environment VARCHAR(32) NOT NULL, \n'
 '\tbinding_version BIGINT NOT NULL, \n'
 '\torder_account_id VARCHAR(128) NOT NULL, \n'
 '\trefund_account_id VARCHAR(128) NOT NULL, \n'
 '\tbound_poi_id VARCHAR(128) NOT NULL, \n'
 '\tdataset_version VARCHAR(80), \n'
 '\tscenario VARCHAR(80), \n'
 '\tcontract_version VARCHAR(64) NOT NULL, \n'
 '\tidentity_hash CHAR(64) NOT NULL, \n'
 '\tfixture_business_date DATE, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT uq_source_scopes_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT ck_source_scopes_identity_hash_sha256 CHECK (identity_hash IS NULL OR identity_hash ~ '
 "'^[0-9a-f]{64}$'), \n"
 '\tCONSTRAINT ck_source_scopes_platform CHECK ("platform" IN (\'DOUYIN_LIFE\')), \n'
 '\tCONSTRAINT ck_source_scopes_provider_environment CHECK ("provider_environment" IN (\'LOCAL_MOCK\', '
 "'DOUYIN_PRODUCTION', 'DOUYIN_OFFICIAL_TEST')), \n"
 '\tCONSTRAINT ck_source_scopes_binding_version CHECK (binding_version > 0), \n'
 "\tCONSTRAINT ck_source_scopes_environment_identity CHECK ((provider_environment='LOCAL_MOCK' AND "
 "dataset_version IS NOT NULL AND scenario IS NOT NULL) OR (provider_environment<>'LOCAL_MOCK' AND "
 'dataset_version IS NULL AND scenario IS NULL AND fixture_business_date IS NULL)), \n'
 '\tCONSTRAINT uq_source_scopes_connection_identity UNIQUE (tenant_id, store_id, connection_id, '
 'provider_environment, identity_hash), \n'
 '\tCONSTRAINT uq_source_scopes_connection_id UNIQUE (tenant_id, store_id, connection_id, id), \n'
 '\tCONSTRAINT uq_source_scopes_order_account UNIQUE (tenant_id, store_id, id, order_account_id)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE connection_checks (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tconnection_id UUID NOT NULL, \n'
 '\ttask_id UUID NOT NULL, \n'
 '\tbinding_version BIGINT NOT NULL, \n'
 '\tcredential_version VARCHAR(64) NOT NULL, \n'
 '\tresult VARCHAR(32) NOT NULL, \n'
 '\tcapabilities JSONB NOT NULL, \n'
 '\tcandidate_pois JSONB NOT NULL, \n'
 '\taccount_scope JSONB NOT NULL, \n'
 '\tcompleted_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\texpires_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT uq_connection_checks_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT ck_connection_checks_capabilities_structure CHECK (capabilities IS NULL OR '
 "jsonb_typeof(capabilities) IN ('object','array')), \n"
 '\tCONSTRAINT ck_connection_checks_candidate_pois_structure CHECK (candidate_pois IS NULL OR '
 "jsonb_typeof(candidate_pois) IN ('object','array')), \n"
 '\tCONSTRAINT ck_connection_checks_account_scope_structure CHECK (account_scope IS NULL OR '
 "jsonb_typeof(account_scope) IN ('object','array')), \n"
 '\tCONSTRAINT uq_connection_checks_task UNIQUE (task_id), \n'
 '\tCONSTRAINT ck_connection_checks_result CHECK ("result" IN (\'READY\', \'NEED_AUTH\', '
 "'PERMISSION_MISSING', 'UNSUPPORTED_ACCOUNT', 'CHECK_FAILED')), \n"
 "\tCONSTRAINT ck_connection_checks_expiry CHECK (expires_at = completed_at + interval '5 minutes' AND "
 'binding_version > 0)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE connection_verifications (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tconnection_id UUID NOT NULL, \n'
 '\tverification_type VARCHAR(32) NOT NULL, \n'
 '\tprovider_environment VARCHAR(32) NOT NULL, \n'
 '\tbinding_version BIGINT NOT NULL, \n'
 '\tcredential_version VARCHAR(64) NOT NULL, \n'
 '\tcontract_version VARCHAR(64) NOT NULL, \n'
 '\tresult VARCHAR(16) NOT NULL, \n'
 '\tevidence_refs JSONB NOT NULL, \n'
 '\tcapability_results JSONB NOT NULL, \n'
 '\tverified_by UUID NOT NULL, \n'
 '\tverified_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\tsupersedes_id UUID, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT uq_connection_verifications_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT ck_connection_verifications_evidence_refs_structure CHECK (evidence_refs IS NULL OR '
 "jsonb_typeof(evidence_refs) IN ('object','array')), \n"
 '\tCONSTRAINT ck_connection_verifications_capability_results_structure CHECK (capability_results IS NULL OR '
 "jsonb_typeof(capability_results) IN ('object','array')), \n"
 '\tCONSTRAINT ck_connection_verifications_verification_type CHECK ("verification_type" IN '
 "('ACCOUNT_SCOPE', 'CONTRACT_ACCEPTANCE')), \n"
 '\tCONSTRAINT ck_connection_verifications_provider_environment CHECK ("provider_environment" IN '
 "('LOCAL_MOCK', 'DOUYIN_PRODUCTION', 'DOUYIN_OFFICIAL_TEST')), \n"
 '\tCONSTRAINT ck_connection_verifications_result CHECK ("result" IN (\'PASSED\', \'FAILED\', '
 "'REVOKED')), \n"
 '\tCONSTRAINT ck_connection_verifications_binding_version CHECK (binding_version > 0)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE worker_heartbeats (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\tinstance_key VARCHAR(128) NOT NULL, \n'
 '\tdeployment_version VARCHAR(128) NOT NULL, \n'
 '\tstarted_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\theartbeat_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\tstatus VARCHAR(16) NOT NULL, \n'
 '\tcapabilities JSONB NOT NULL, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_worker_heartbeats_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT ck_worker_heartbeats_capabilities_structure CHECK (capabilities IS NULL OR '
 "jsonb_typeof(capabilities) IN ('object','array')), \n"
 '\tCONSTRAINT uq_worker_heartbeats_instance UNIQUE (instance_key), \n'
 '\tCONSTRAINT ck_worker_heartbeats_status CHECK ("status" IN (\'RUNNING\', \'STOPPING\', \'STOPPED\'))\n'
 ')\n'
 '\n',
 'ALTER TABLE tasks ADD COLUMN row_version BIGINT DEFAULT 1 NOT NULL',
 'ALTER TABLE tasks ADD COLUMN tenant_id UUID',
 'ALTER TABLE tasks ADD COLUMN store_id UUID',
 'ALTER TABLE tasks ADD COLUMN source_scope_id UUID',
 "ALTER TABLE tasks ADD COLUMN task_type VARCHAR(32) DEFAULT 'legacy_echo' NOT NULL",
 'ALTER TABLE tasks ADD COLUMN connection_id UUID',
 'ALTER TABLE tasks ADD COLUMN binding_version BIGINT',
 'ALTER TABLE tasks ADD COLUMN mode_version BIGINT',
 'ALTER TABLE tasks ADD COLUMN requested_by UUID',
 "ALTER TABLE tasks ADD COLUMN trigger VARCHAR(16) DEFAULT 'legacy' NOT NULL",
 'ALTER TABLE tasks ADD COLUMN parent_task_id UUID',
 "ALTER TABLE tasks ADD COLUMN input_snapshot JSONB DEFAULT '{}'::jsonb NOT NULL",
 "ALTER TABLE tasks ADD COLUMN checkpoint JSONB DEFAULT '{}'::jsonb NOT NULL",
 'ALTER TABLE tasks ADD COLUMN rule_version VARCHAR(64)',
 'ALTER TABLE tasks ADD COLUMN contract_version VARCHAR(64)',
 'ALTER TABLE tasks ADD COLUMN execution_timeout_seconds INTEGER DEFAULT 180 NOT NULL',
 'ALTER TABLE tasks ADD COLUMN deadline_at TIMESTAMP WITH TIME ZONE',
 'ALTER TABLE tasks ADD COLUMN not_before TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL',
 'ALTER TABLE tasks ADD COLUMN attempt_count INTEGER DEFAULT 0 NOT NULL',
 'ALTER TABLE tasks ADD COLUMN takeover_count INTEGER DEFAULT 0 NOT NULL',
 'ALTER TABLE tasks ADD COLUMN lease_version BIGINT DEFAULT 0 NOT NULL',
 'ALTER TABLE tasks ADD COLUMN last_event_seq BIGINT DEFAULT 0 NOT NULL',
 'ALTER TABLE tasks ADD COLUMN lease_owner UUID',
 'ALTER TABLE tasks ADD COLUMN lease_expires_at TIMESTAMP WITH TIME ZONE',
 'ALTER TABLE tasks ADD COLUMN heartbeat_at TIMESTAMP WITH TIME ZONE',
 'ALTER TABLE tasks ADD COLUMN cancel_requested_at TIMESTAMP WITH TIME ZONE',
 'ALTER TABLE tasks ADD COLUMN tool_call_limit INTEGER DEFAULT 200 NOT NULL',
 'ALTER TABLE tasks ADD COLUMN tool_calls_used INTEGER DEFAULT 0 NOT NULL',
 'ALTER TABLE tasks ADD COLUMN result_ref JSONB',
 'ALTER TABLE tasks ADD COLUMN error_code VARCHAR(64)',
 'ALTER TABLE tasks ADD COLUMN error_message VARCHAR(1000)',
 'ALTER TABLE tasks ALTER COLUMN created_at SET DEFAULT now()',
 'ALTER TABLE tasks ALTER COLUMN updated_at SET DEFAULT now()',
 "ALTER TABLE tasks ALTER COLUMN status SET DEFAULT 'queued'",
 "ALTER TABLE tasks ADD CONSTRAINT ck_tasks_business_versions CHECK (task_type='legacy_echo' OR "
 '(binding_version IS NOT NULL AND mode_version IS NOT NULL))',
 'ALTER TABLE tasks ADD CONSTRAINT ck_tasks_checkpoint_structure CHECK (checkpoint IS NULL OR '
 "jsonb_typeof(checkpoint) IN ('object','array'))",
 'ALTER TABLE tasks ADD CONSTRAINT ck_tasks_input_snapshot_structure CHECK (input_snapshot IS NULL OR '
 "jsonb_typeof(input_snapshot) IN ('object','array'))",
 'ALTER TABLE tasks ADD CONSTRAINT ck_tasks_limits CHECK (execution_timeout_seconds > 0 AND attempt_count >= '
 '0 AND takeover_count BETWEEN 0 AND 2 AND lease_version >= 0 AND last_event_seq >= 0 AND tool_call_limit >= '
 '0 AND tool_calls_used BETWEEN 0 AND tool_call_limit)',
 "ALTER TABLE tasks ADD CONSTRAINT ck_tasks_manual_user CHECK (trigger<>'manual' OR requested_by IS NOT "
 'NULL)',
 'ALTER TABLE tasks ADD CONSTRAINT ck_tasks_result_ref_structure CHECK (result_ref IS NULL OR '
 "jsonb_typeof(result_ref) IN ('object','array'))",
 'ALTER TABLE tasks ADD CONSTRAINT ck_tasks_row_version CHECK (row_version > 0)',
 "ALTER TABLE tasks ADD CONSTRAINT ck_tasks_running_lease CHECK (task_type='legacy_echo' OR "
 "status<>'running' OR (lease_owner IS NOT NULL AND lease_expires_at IS NOT NULL AND heartbeat_at IS NOT "
 'NULL AND deadline_at IS NOT NULL))',
 "ALTER TABLE tasks ADD CONSTRAINT ck_tasks_scope CHECK ((task_type='legacy_echo' AND tenant_id IS NULL AND "
 "store_id IS NULL AND source_scope_id IS NULL AND connection_id IS NULL AND trigger='legacy') OR "
 "(task_type<>'legacy_echo' AND tenant_id IS NOT NULL AND store_id IS NOT NULL AND connection_id IS NOT NULL "
 'AND binding_version > 0 AND mode_version > 0 AND rule_version IS NOT NULL AND contract_version IS NOT NULL '
 "AND trigger<>'legacy' AND (task_type='check_connection' OR source_scope_id IS NOT NULL)))",
 'ALTER TABLE tasks ADD CONSTRAINT ck_tasks_status CHECK ("status" IN (\'queued\', \'running\', '
 "'succeeded', 'partial', 'failed', 'cancelled', 'timed_out', 'blocked'))",
 'ALTER TABLE tasks ADD CONSTRAINT ck_tasks_task_type CHECK ("task_type" IN (\'legacy_echo\', '
 "'check_connection', 'sync_store', 'build_daily_report', 'propose_package'))",
 'ALTER TABLE tasks ADD CONSTRAINT ck_tasks_trigger CHECK ("trigger" IN (\'manual\', \'schedule\', '
 "'mode_switch', 'backfill', 'legacy'))",
 'ALTER TABLE tasks ADD CONSTRAINT uq_tasks_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id)',
 'ALTER TABLE tasks ADD CONSTRAINT uq_tasks_tenant_store_id UNIQUE (tenant_id, store_id, id)',
 '\n'
 'CREATE TABLE task_runs (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID, \n'
 '\ttask_id UUID NOT NULL, \n'
 '\tattempt_no INTEGER NOT NULL, \n'
 '\tworker_id UUID NOT NULL, \n'
 '\tlease_version BIGINT NOT NULL, \n'
 '\tstatus VARCHAR(16) NOT NULL, \n'
 '\tstarted_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\tdeadline_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\theartbeat_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\tlease_expires_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\tfinished_at TIMESTAMP WITH TIME ZONE, \n'
 '\terror_code VARCHAR(64), \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT uq_task_runs_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_task_runs_task_attempt UNIQUE (task_id, attempt_no), \n'
 '\tCONSTRAINT uq_task_runs_task_lease UNIQUE (task_id, lease_version), \n'
 '\tCONSTRAINT uq_task_runs_task_id UNIQUE (tenant_id, store_id, task_id, id), \n'
 '\tCONSTRAINT uq_task_runs_scope_task_id UNIQUE (tenant_id, store_id, source_scope_id, task_id, id), \n'
 '\tCONSTRAINT ck_task_runs_status CHECK ("status" IN (\'RUNNING\', \'SUCCEEDED\', \'PARTIAL\', \'FAILED\', '
 "'LOST_LEASE', 'CANCELLED', 'TIMED_OUT')), \n"
 '\tCONSTRAINT ck_task_runs_attempt CHECK (attempt_no >= 1 AND lease_version > 0 AND deadline_at > '
 'started_at), \n'
 '\tCONSTRAINT uq_task_runs_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE task_events (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID, \n'
 '\ttask_id UUID NOT NULL, \n'
 '\tevent_seq BIGINT NOT NULL, \n'
 '\tevent_type VARCHAR(64) NOT NULL, \n'
 '\tpayload JSONB NOT NULL, \n'
 '\ttask_run_id UUID, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT uq_task_events_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT ck_task_events_payload_structure CHECK (payload IS NULL OR jsonb_typeof(payload) IN '
 "('object','array')), \n"
 '\tCONSTRAINT uq_task_events_task_sequence UNIQUE (task_id, event_seq), \n'
 '\tCONSTRAINT ck_task_events_sequence CHECK (event_seq > 0), \n'
 '\tCONSTRAINT ck_task_events_payload_size CHECK (octet_length(payload::text) <= 16384)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE tool_invocations (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID, \n'
 '\ttask_id UUID NOT NULL, \n'
 '\ttask_run_id UUID NOT NULL, \n'
 '\tcall_seq INTEGER NOT NULL, \n'
 '\tattempt_no INTEGER NOT NULL, \n'
 '\ttool_name VARCHAR(64) NOT NULL, \n'
 '\tinput_summary JSONB NOT NULL, \n'
 '\toutput_summary JSONB NOT NULL, \n'
 '\tstatus VARCHAR(16) NOT NULL, \n'
 '\tduration_ms BIGINT NOT NULL, \n'
 '\thttp_status INTEGER, \n'
 '\tprovider_error_code VARCHAR(128), \n'
 '\tplatform_logid VARCHAR(128), \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT uq_tool_invocations_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT ck_tool_invocations_input_summary_structure CHECK (input_summary IS NULL OR '
 "jsonb_typeof(input_summary) IN ('object','array')), \n"
 '\tCONSTRAINT ck_tool_invocations_output_summary_structure CHECK (output_summary IS NULL OR '
 "jsonb_typeof(output_summary) IN ('object','array')), \n"
 '\tCONSTRAINT uq_tool_invocations_run_call_attempt UNIQUE (task_run_id, call_seq, attempt_no), \n'
 '\tCONSTRAINT ck_tool_invocations_status CHECK ("status" IN (\'SUCCEEDED\', \'FAILED\', \'TIMED_OUT\')), \n'
 '\tCONSTRAINT ck_tool_invocations_counts CHECK (call_seq > 0 AND attempt_no > 0 AND duration_ms >= 0), \n'
 '\tCONSTRAINT ck_tool_invocations_summary_size CHECK (octet_length(input_summary::text) + '
 'octet_length(output_summary::text) <= 16384)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE sync_batches (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\ttask_id UUID NOT NULL, \n'
 '\tbinding_version BIGINT NOT NULL, \n'
 '\trequested_from TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\trequested_to TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\tstatus VARCHAR(16) NOT NULL, \n'
 '\tcontract_version VARCHAR(64) NOT NULL, \n'
 '\tcoverage JSONB NOT NULL, \n'
 '\tstarted_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\tfinished_at TIMESTAMP WITH TIME ZONE, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_sync_batches_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT uq_sync_batches_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_sync_batches_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT ck_sync_batches_coverage_structure CHECK (coverage IS NULL OR jsonb_typeof(coverage) IN '
 "('object','array')), \n"
 '\tCONSTRAINT uq_sync_batches_task UNIQUE (task_id), \n'
 '\tCONSTRAINT uq_sync_batches_scope_task_id UNIQUE (tenant_id, store_id, source_scope_id, task_id, id), \n'
 '\tCONSTRAINT ck_sync_batches_status CHECK ("status" IN (\'RUNNING\', \'COMPLETE\', \'PARTIAL\', '
 "'FAILED', 'CANCELLED')), \n"
 '\tCONSTRAINT ck_sync_batches_window CHECK (requested_from < requested_to AND binding_version > 0)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE sync_partitions (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\tbatch_id UUID NOT NULL, \n'
 '\tendpoint VARCHAR(32) NOT NULL, \n'
 '\tquery_basis VARCHAR(32) NOT NULL, \n'
 '\twindow_start TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\twindow_end TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\tstatus VARCHAR(16) NOT NULL, \n'
 '\tcheckpoint JSONB NOT NULL, \n'
 '\tsuccessful_watermark TIMESTAMP WITH TIME ZONE, \n'
 '\trows_seen BIGINT DEFAULT 0 NOT NULL, \n'
 '\trows_upserted BIGINT DEFAULT 0 NOT NULL, \n'
 '\tpages_committed BIGINT DEFAULT 0 NOT NULL, \n'
 '\tlease_version BIGINT DEFAULT 0 NOT NULL, \n'
 '\ttask_run_id UUID, \n'
 '\tlease_expires_at TIMESTAMP WITH TIME ZONE, \n'
 "\tquality_issues JSONB DEFAULT '[]'::jsonb NOT NULL, \n"
 "\tconflicts JSONB DEFAULT '[]'::jsonb NOT NULL, \n"
 '\terror_code VARCHAR(128), \n'
 '\tplatform_logid VARCHAR(128), \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_sync_partitions_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT uq_sync_partitions_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_sync_partitions_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT ck_sync_partitions_checkpoint_structure CHECK (checkpoint IS NULL OR jsonb_typeof(checkpoint) '
 "IN ('object','array')), \n"
 '\tCONSTRAINT ck_sync_partitions_quality_issues_structure CHECK (quality_issues IS NULL OR '
 "jsonb_typeof(quality_issues) IN ('object','array')), \n"
 '\tCONSTRAINT ck_sync_partitions_conflicts_structure CHECK (conflicts IS NULL OR jsonb_typeof(conflicts) IN '
 "('object','array')), \n"
 '\tCONSTRAINT ck_sync_partitions_endpoint CHECK ("endpoint" IN (\'PRODUCTS\', \'ORDERS\', '
 "'VERIFICATIONS', 'AFTER_SALES')), \n"
 '\tCONSTRAINT ck_sync_partitions_query_basis CHECK ("query_basis" IN (\'SNAPSHOT\', \'CREATED_AT\', '
 "'UPDATED_AT', 'VERIFIED_AT', 'REFUND_COMPLETED_AT')), \n"
 '\tCONSTRAINT ck_sync_partitions_status CHECK ("status" IN (\'QUEUED\', \'RUNNING\', \'COMPLETE\', '
 "'PARTIAL', 'FAILED', 'CANCELLED')), \n"
 '\tCONSTRAINT ck_sync_partitions_window_counts CHECK (window_start < window_end AND rows_seen >= 0 AND '
 'rows_upserted >= 0 AND pages_committed >= 0 AND lease_version >= 0), \n'
 '\tCONSTRAINT uq_sync_partitions_batch_window UNIQUE (batch_id, endpoint, query_basis, window_start, '
 'window_end)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE platform_products (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\tlast_seen_batch_id UUID NOT NULL, \n'
 '\tplatform_updated_at TIMESTAMP WITH TIME ZONE, \n'
 '\tobserved_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\traw_minimal JSONB, \n'
 '\traw_expires_at TIMESTAMP WITH TIME ZONE, \n'
 "\tquality_issues JSONB DEFAULT '[]'::jsonb NOT NULL, \n"
 '\tnormalized_hash CHAR(64) NOT NULL, \n'
 '\tplatform_product_id VARCHAR(128) NOT NULL, \n'
 '\tplatform_sku_id VARCHAR(128), \n'
 '\tname VARCHAR(300), \n'
 '\tproduct_type_raw VARCHAR(64), \n'
 '\tstatus_raw VARCHAR(64), \n'
 '\tsupport_status VARCHAR(32) NOT NULL, \n'
 '\tvisible BOOLEAN DEFAULT true NOT NULL, \n'
 '\tdetails JSONB NOT NULL, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_platform_products_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT uq_platform_products_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_platform_products_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT ck_platform_products_raw_minimal_structure CHECK (raw_minimal IS NULL OR '
 "jsonb_typeof(raw_minimal) IN ('object','array')), \n"
 '\tCONSTRAINT ck_platform_products_quality_issues_structure CHECK (quality_issues IS NULL OR '
 "jsonb_typeof(quality_issues) IN ('object','array')), \n"
 '\tCONSTRAINT ck_platform_products_normalized_hash_sha256 CHECK (normalized_hash IS NULL OR normalized_hash '
 "~ '^[0-9a-f]{64}$'), \n"
 '\tCONSTRAINT ck_platform_products_details_structure CHECK (details IS NULL OR jsonb_typeof(details) IN '
 "('object','array')), \n"
 '\tCONSTRAINT ck_platform_products_raw_expiry CHECK (raw_minimal IS NULL OR raw_expires_at IS NOT NULL), \n'
 '\tCONSTRAINT uq_platform_products_platform_id UNIQUE (tenant_id, store_id, source_scope_id, '
 'platform_product_id), \n'
 '\tCONSTRAINT ck_platform_products_support_status CHECK ("support_status" IN (\'SUPPORTED\', '
 "'NEEDS_MAPPING', 'UNSUPPORTED'))\n"
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE platform_orders (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\tlast_seen_batch_id UUID NOT NULL, \n'
 '\tplatform_updated_at TIMESTAMP WITH TIME ZONE, \n'
 '\tobserved_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\traw_minimal JSONB, \n'
 '\traw_expires_at TIMESTAMP WITH TIME ZONE, \n'
 "\tquality_issues JSONB DEFAULT '[]'::jsonb NOT NULL, \n"
 '\tnormalized_hash CHAR(64) NOT NULL, \n'
 '\tplatform_order_id VARCHAR(128) NOT NULL, \n'
 '\tmerchant_account_id VARCHAR(128) NOT NULL, \n'
 '\tstatus_raw VARCHAR(64), \n'
 '\torder_type_raw VARCHAR(64), \n'
 '\tordered_at TIMESTAMP WITH TIME ZONE, \n'
 '\tpaid_at TIMESTAMP WITH TIME ZONE, \n'
 '\tpaid_amount_fen BIGINT, \n'
 '\tquantity INTEGER, \n'
 '\tpayment_fact_quality VARCHAR(16) NOT NULL, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_platform_orders_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT uq_platform_orders_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_platform_orders_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT ck_platform_orders_raw_minimal_structure CHECK (raw_minimal IS NULL OR '
 "jsonb_typeof(raw_minimal) IN ('object','array')), \n"
 '\tCONSTRAINT ck_platform_orders_quality_issues_structure CHECK (quality_issues IS NULL OR '
 "jsonb_typeof(quality_issues) IN ('object','array')), \n"
 '\tCONSTRAINT ck_platform_orders_normalized_hash_sha256 CHECK (normalized_hash IS NULL OR normalized_hash ~ '
 "'^[0-9a-f]{64}$'), \n"
 '\tCONSTRAINT ck_platform_orders_raw_expiry CHECK (raw_minimal IS NULL OR raw_expires_at IS NOT NULL), \n'
 '\tCONSTRAINT uq_platform_orders_platform_id UNIQUE (tenant_id, store_id, source_scope_id, '
 'platform_order_id), \n'
 '\tCONSTRAINT ck_platform_orders_payment_fact_quality CHECK ("payment_fact_quality" IN (\'COMPLETE\', '
 "'PARTIAL', 'UNAVAILABLE')), \n"
 '\tCONSTRAINT ck_platform_orders_amount_quantity CHECK ((paid_amount_fen IS NULL OR paid_amount_fen >= 0) '
 'AND (quantity IS NULL OR quantity >= 0))\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE order_items (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\tlast_seen_batch_id UUID NOT NULL, \n'
 '\tplatform_updated_at TIMESTAMP WITH TIME ZONE, \n'
 '\tobserved_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\traw_minimal JSONB, \n'
 '\traw_expires_at TIMESTAMP WITH TIME ZONE, \n'
 "\tquality_issues JSONB DEFAULT '[]'::jsonb NOT NULL, \n"
 '\tnormalized_hash CHAR(64) NOT NULL, \n'
 '\torder_id UUID NOT NULL, \n'
 '\titem_key CHAR(64) NOT NULL, \n'
 '\tplatform_product_id VARCHAR(128) NOT NULL, \n'
 '\tplatform_sku_id VARCHAR(128), \n'
 '\tproduct_id UUID, \n'
 '\tname_snapshot VARCHAR(300), \n'
 '\tquantity INTEGER NOT NULL, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_order_items_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT uq_order_items_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_order_items_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT ck_order_items_raw_minimal_structure CHECK (raw_minimal IS NULL OR jsonb_typeof(raw_minimal) '
 "IN ('object','array')), \n"
 '\tCONSTRAINT ck_order_items_quality_issues_structure CHECK (quality_issues IS NULL OR '
 "jsonb_typeof(quality_issues) IN ('object','array')), \n"
 '\tCONSTRAINT ck_order_items_normalized_hash_sha256 CHECK (normalized_hash IS NULL OR normalized_hash ~ '
 "'^[0-9a-f]{64}$'), \n"
 "\tCONSTRAINT ck_order_items_item_key_sha256 CHECK (item_key IS NULL OR item_key ~ '^[0-9a-f]{64}$'), \n"
 '\tCONSTRAINT ck_order_items_raw_expiry CHECK (raw_minimal IS NULL OR raw_expires_at IS NOT NULL), \n'
 '\tCONSTRAINT uq_order_items_order_item UNIQUE (order_id, item_key), \n'
 '\tCONSTRAINT uq_order_items_scope_order_id UNIQUE (tenant_id, store_id, source_scope_id, order_id, id), \n'
 '\tCONSTRAINT ck_order_items_quantity CHECK (quantity > 0)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE platform_certificates (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\tlast_seen_batch_id UUID NOT NULL, \n'
 '\tplatform_updated_at TIMESTAMP WITH TIME ZONE, \n'
 '\tobserved_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\traw_minimal JSONB, \n'
 '\traw_expires_at TIMESTAMP WITH TIME ZONE, \n'
 "\tquality_issues JSONB DEFAULT '[]'::jsonb NOT NULL, \n"
 '\tnormalized_hash CHAR(64) NOT NULL, \n'
 '\tplatform_certificate_id VARCHAR(128) NOT NULL, \n'
 '\torder_id UUID NOT NULL, \n'
 '\tplatform_order_item_id VARCHAR(128), \n'
 '\torder_item_id UUID, \n'
 '\titem_status_raw VARCHAR(64), \n'
 '\titem_updated_at TIMESTAMP WITH TIME ZONE, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_platform_certificates_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT uq_platform_certificates_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_platform_certificates_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT ck_platform_certificates_raw_minimal_structure CHECK (raw_minimal IS NULL OR '
 "jsonb_typeof(raw_minimal) IN ('object','array')), \n"
 '\tCONSTRAINT ck_platform_certificates_quality_issues_structure CHECK (quality_issues IS NULL OR '
 "jsonb_typeof(quality_issues) IN ('object','array')), \n"
 '\tCONSTRAINT ck_platform_certificates_normalized_hash_sha256 CHECK (normalized_hash IS NULL OR '
 "normalized_hash ~ '^[0-9a-f]{64}$'), \n"
 '\tCONSTRAINT ck_platform_certificates_raw_expiry CHECK (raw_minimal IS NULL OR raw_expires_at IS NOT '
 'NULL), \n'
 '\tCONSTRAINT uq_platform_certificates_platform_id UNIQUE (tenant_id, store_id, source_scope_id, '
 'platform_certificate_id)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE verification_records (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\tlast_seen_batch_id UUID NOT NULL, \n'
 '\tplatform_updated_at TIMESTAMP WITH TIME ZONE, \n'
 '\tobserved_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\traw_minimal JSONB, \n'
 '\traw_expires_at TIMESTAMP WITH TIME ZONE, \n'
 "\tquality_issues JSONB DEFAULT '[]'::jsonb NOT NULL, \n"
 '\tnormalized_hash CHAR(64) NOT NULL, \n'
 '\tplatform_verify_id VARCHAR(128) NOT NULL, \n'
 '\tplatform_certificate_id VARCHAR(128), \n'
 '\tcertificate_id UUID, \n'
 '\tverified_poi_id VARCHAR(128) NOT NULL, \n'
 '\tverified_at TIMESTAMP WITH TIME ZONE, \n'
 '\tamount_fen BIGINT, \n'
 '\tstatus_raw VARCHAR(64), \n'
 '\teffective_status VARCHAR(16) NOT NULL, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_verification_records_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT uq_verification_records_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_verification_records_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT ck_verification_records_raw_minimal_structure CHECK (raw_minimal IS NULL OR '
 "jsonb_typeof(raw_minimal) IN ('object','array')), \n"
 '\tCONSTRAINT ck_verification_records_quality_issues_structure CHECK (quality_issues IS NULL OR '
 "jsonb_typeof(quality_issues) IN ('object','array')), \n"
 '\tCONSTRAINT ck_verification_records_normalized_hash_sha256 CHECK (normalized_hash IS NULL OR '
 "normalized_hash ~ '^[0-9a-f]{64}$'), \n"
 '\tCONSTRAINT ck_verification_records_raw_expiry CHECK (raw_minimal IS NULL OR raw_expires_at IS NOT '
 'NULL), \n'
 '\tCONSTRAINT uq_verification_records_platform_id UNIQUE (tenant_id, store_id, source_scope_id, '
 'platform_verify_id), \n'
 '\tCONSTRAINT ck_verification_records_effective_status CHECK ("effective_status" IN (\'EFFECTIVE\', '
 "'CANCELLED', 'UNKNOWN')), \n"
 '\tCONSTRAINT ck_verification_records_amount CHECK (amount_fen IS NULL OR amount_fen >= 0)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE after_sale_orders (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\tlast_seen_batch_id UUID NOT NULL, \n'
 '\tplatform_updated_at TIMESTAMP WITH TIME ZONE, \n'
 '\tobserved_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\traw_minimal JSONB, \n'
 '\traw_expires_at TIMESTAMP WITH TIME ZONE, \n'
 "\tquality_issues JSONB DEFAULT '[]'::jsonb NOT NULL, \n"
 '\tnormalized_hash CHAR(64) NOT NULL, \n'
 '\tplatform_after_sale_id VARCHAR(128) NOT NULL, \n'
 '\tplatform_order_id VARCHAR(128), \n'
 '\torder_id UUID, \n'
 '\tstatus_raw VARCHAR(64), \n'
 '\tnormalized_status VARCHAR(16) NOT NULL, \n'
 '\tcompleted_business_date DATE, \n'
 '\tcompleted_date_evidence JSONB NOT NULL, \n'
 '\tdate_membership_quality VARCHAR(16) NOT NULL, \n'
 '\tamount_raw JSONB, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_after_sale_orders_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT uq_after_sale_orders_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_after_sale_orders_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT ck_after_sale_orders_raw_minimal_structure CHECK (raw_minimal IS NULL OR '
 "jsonb_typeof(raw_minimal) IN ('object','array')), \n"
 '\tCONSTRAINT ck_after_sale_orders_quality_issues_structure CHECK (quality_issues IS NULL OR '
 "jsonb_typeof(quality_issues) IN ('object','array')), \n"
 '\tCONSTRAINT ck_after_sale_orders_normalized_hash_sha256 CHECK (normalized_hash IS NULL OR normalized_hash '
 "~ '^[0-9a-f]{64}$'), \n"
 '\tCONSTRAINT ck_after_sale_orders_completed_date_evidence_structure CHECK (completed_date_evidence IS NULL '
 "OR jsonb_typeof(completed_date_evidence) IN ('object','array')), \n"
 '\tCONSTRAINT ck_after_sale_orders_amount_raw_structure CHECK (amount_raw IS NULL OR '
 "jsonb_typeof(amount_raw) IN ('object','array')), \n"
 '\tCONSTRAINT ck_after_sale_orders_raw_expiry CHECK (raw_minimal IS NULL OR raw_expires_at IS NOT NULL), \n'
 '\tCONSTRAINT uq_after_sale_orders_platform_id UNIQUE (tenant_id, store_id, source_scope_id, '
 'platform_after_sale_id), \n'
 '\tCONSTRAINT ck_after_sale_orders_normalized_status CHECK ("normalized_status" IN (\'SUCCESS\', '
 "'PENDING', 'FAILED', 'UNKNOWN')), \n"
 '\tCONSTRAINT ck_after_sale_orders_date_membership_quality CHECK ("date_membership_quality" IN '
 "('COMPLETE', 'PARTIAL', 'UNAVAILABLE'))\n"
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE refund_items (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\tlast_seen_batch_id UUID NOT NULL, \n'
 '\tplatform_updated_at TIMESTAMP WITH TIME ZONE, \n'
 '\tobserved_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\traw_minimal JSONB, \n'
 '\traw_expires_at TIMESTAMP WITH TIME ZONE, \n'
 "\tquality_issues JSONB DEFAULT '[]'::jsonb NOT NULL, \n"
 '\tnormalized_hash CHAR(64) NOT NULL, \n'
 '\tafter_sale_id UUID NOT NULL, \n'
 '\tplatform_refund_id VARCHAR(128) NOT NULL, \n'
 '\tstatus_raw VARCHAR(64), \n'
 '\tamount_raw JSONB, \n'
 '\ttime_raw JSONB, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_refund_items_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT uq_refund_items_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_refund_items_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT ck_refund_items_raw_minimal_structure CHECK (raw_minimal IS NULL OR jsonb_typeof(raw_minimal) '
 "IN ('object','array')), \n"
 '\tCONSTRAINT ck_refund_items_quality_issues_structure CHECK (quality_issues IS NULL OR '
 "jsonb_typeof(quality_issues) IN ('object','array')), \n"
 '\tCONSTRAINT ck_refund_items_normalized_hash_sha256 CHECK (normalized_hash IS NULL OR normalized_hash ~ '
 "'^[0-9a-f]{64}$'), \n"
 '\tCONSTRAINT ck_refund_items_amount_raw_structure CHECK (amount_raw IS NULL OR jsonb_typeof(amount_raw) IN '
 "('object','array')), \n"
 '\tCONSTRAINT ck_refund_items_time_raw_structure CHECK (time_raw IS NULL OR jsonb_typeof(time_raw) IN '
 "('object','array')), \n"
 '\tCONSTRAINT ck_refund_items_raw_expiry CHECK (raw_minimal IS NULL OR raw_expires_at IS NOT NULL), \n'
 '\tCONSTRAINT uq_refund_items_platform_id UNIQUE (tenant_id, store_id, source_scope_id, '
 'platform_refund_id)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE package_inputs (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\tproduct_id UUID NOT NULL, \n'
 '\tinput_version BIGINT NOT NULL, \n'
 '\tpackage_kind VARCHAR(32) NOT NULL, \n'
 '\tplatform_sku_id VARCHAR(128), \n'
 '\tsku_evidence JSONB NOT NULL, \n'
 '\tpackage_content JSONB NOT NULL, \n'
 '\tinput_hash CHAR(64) NOT NULL, \n'
 '\tconfirmed_by UUID NOT NULL, \n'
 '\tconfirmed_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\tsource_kind VARCHAR(32) NOT NULL, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT uq_package_inputs_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_package_inputs_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT ck_package_inputs_sku_evidence_structure CHECK (sku_evidence IS NULL OR '
 "jsonb_typeof(sku_evidence) IN ('object','array')), \n"
 '\tCONSTRAINT ck_package_inputs_package_content_structure CHECK (package_content IS NULL OR '
 "jsonb_typeof(package_content) IN ('object','array')), \n"
 '\tCONSTRAINT ck_package_inputs_input_hash_sha256 CHECK (input_hash IS NULL OR input_hash ~ '
 "'^[0-9a-f]{64}$'), \n"
 '\tCONSTRAINT uq_package_inputs_product_version UNIQUE (product_id, input_version), \n'
 '\tCONSTRAINT uq_package_inputs_scope_product_id UNIQUE (tenant_id, store_id, source_scope_id, product_id, '
 'id), \n'
 '\tCONSTRAINT ck_package_inputs_package_kind CHECK ("package_kind" IN (\'SINGLE_SKU_CONFIRMED\', '
 "'INTERNAL_UNMAPPED')), \n"
 '\tCONSTRAINT ck_package_inputs_source_kind CHECK ("source_kind" IN (\'OWNER_INPUT\', '
 "'EXAMPLE_OWNER_INPUT')), \n"
 '\tCONSTRAINT ck_package_inputs_version CHECK (input_version > 0), \n'
 "\tCONSTRAINT ck_package_inputs_sku_mapping CHECK (package_kind<>'INTERNAL_UNMAPPED' OR platform_sku_id IS "
 'NULL)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE cost_versions (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\tproduct_id UUID NOT NULL, \n'
 '\tpackage_input_id UUID NOT NULL, \n'
 '\tcost_version BIGINT NOT NULL, \n'
 '\tingredient_costs JSONB NOT NULL, \n'
 '\tpackaging_cost_fen BIGINT NOT NULL, \n'
 '\ttotal_cost_fen BIGINT NOT NULL, \n'
 '\treference_price_fen BIGINT NOT NULL, \n'
 '\ttarget_margin_bps INTEGER NOT NULL, \n'
 '\tapplicable_from DATE NOT NULL, \n'
 '\tconfirmed_by UUID NOT NULL, \n'
 '\tconfirmed_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\tinput_hash CHAR(64) NOT NULL, \n'
 '\tsource_kind VARCHAR(32) NOT NULL, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT uq_cost_versions_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_cost_versions_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT ck_cost_versions_ingredient_costs_structure CHECK (ingredient_costs IS NULL OR '
 "jsonb_typeof(ingredient_costs) IN ('object','array')), \n"
 '\tCONSTRAINT ck_cost_versions_input_hash_sha256 CHECK (input_hash IS NULL OR input_hash ~ '
 "'^[0-9a-f]{64}$'), \n"
 '\tCONSTRAINT uq_cost_versions_product_version UNIQUE (product_id, cost_version), \n'
 '\tCONSTRAINT uq_cost_versions_scope_product_input_id UNIQUE (tenant_id, store_id, source_scope_id, '
 'product_id, package_input_id, id), \n'
 '\tCONSTRAINT ck_cost_versions_source_kind CHECK ("source_kind" IN (\'OWNER_INPUT\', '
 "'EXAMPLE_OWNER_INPUT')), \n"
 '\tCONSTRAINT ck_cost_versions_amounts CHECK (cost_version > 0 AND packaging_cost_fen >= 0 AND '
 'total_cost_fen >= 0 AND reference_price_fen > 0 AND target_margin_bps BETWEEN 0 AND 9999)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE daily_reports (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\tbusiness_date DATE NOT NULL, \n'
 '\trevision BIGINT NOT NULL, \n'
 '\ttask_id UUID NOT NULL, \n'
 '\tmetric_schema_version VARCHAR(64) NOT NULL, \n'
 '\trule_version VARCHAR(64) NOT NULL, \n'
 '\tmetrics JSONB NOT NULL, \n'
 '\toverall_quality VARCHAR(16) NOT NULL, \n'
 '\tevidence JSONB NOT NULL, \n'
 '\tdata_as_of TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\tsummary_mode VARCHAR(16) NOT NULL, \n'
 '\tsummary TEXT NOT NULL, \n'
 "\tfacts JSONB DEFAULT '[]'::jsonb NOT NULL, \n"
 "\tsuggestions JSONB DEFAULT '[]'::jsonb NOT NULL, \n"
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT uq_daily_reports_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_daily_reports_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT ck_daily_reports_metrics_structure CHECK (metrics IS NULL OR jsonb_typeof(metrics) IN '
 "('object','array')), \n"
 '\tCONSTRAINT ck_daily_reports_evidence_structure CHECK (evidence IS NULL OR jsonb_typeof(evidence) IN '
 "('object','array')), \n"
 '\tCONSTRAINT ck_daily_reports_facts_structure CHECK (facts IS NULL OR jsonb_typeof(facts) IN '
 "('object','array')), \n"
 '\tCONSTRAINT ck_daily_reports_suggestions_structure CHECK (suggestions IS NULL OR '
 "jsonb_typeof(suggestions) IN ('object','array')), \n"
 '\tCONSTRAINT uq_daily_reports_task UNIQUE (task_id), \n'
 '\tCONSTRAINT uq_daily_reports_scope_date_revision UNIQUE (tenant_id, store_id, source_scope_id, '
 'business_date, revision), \n'
 '\tCONSTRAINT ck_daily_reports_overall_quality CHECK ("overall_quality" IN (\'COMPLETE\', \'PARTIAL\')), \n'
 '\tCONSTRAINT ck_daily_reports_summary_mode CHECK ("summary_mode" IN (\'TEMPLATE\', \'LLM\')), \n'
 '\tCONSTRAINT ck_daily_reports_revision CHECK (revision > 0), \n'
 "\tCONSTRAINT ck_daily_reports_summary_items CHECK (jsonb_typeof(facts)='array' AND "
 "jsonb_array_length(facts) <= 3 AND jsonb_typeof(suggestions)='array' AND jsonb_array_length(suggestions) "
 '<= 1)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE package_drafts (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\tproduct_id UUID NOT NULL, \n'
 '\torigin_task_id UUID NOT NULL, \n'
 '\tcurrent_version BIGINT NOT NULL, \n'
 '\tstatus VARCHAR(16) NOT NULL, \n'
 '\tcurrent_confirmation_id UUID, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_package_drafts_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT uq_package_drafts_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_package_drafts_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT uq_package_drafts_scope_product_id UNIQUE (tenant_id, store_id, source_scope_id, product_id, '
 'id), \n'
 '\tCONSTRAINT ck_package_drafts_status CHECK ("status" IN (\'DRAFT\', \'VALIDATED\', \'CONFIRMED\', '
 "'REJECTED')), \n"
 '\tCONSTRAINT ck_package_drafts_current_version CHECK (current_version > 0), \n'
 "\tCONSTRAINT ck_package_drafts_confirmation_status CHECK ((status='CONFIRMED') = (current_confirmation_id "
 'IS NOT NULL))\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE draft_versions (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\tdraft_id UUID NOT NULL, \n'
 '\tproduct_id UUID NOT NULL, \n'
 '\tversion BIGINT NOT NULL, \n'
 '\tpackage_input_id UUID NOT NULL, \n'
 '\tcost_version_id UUID NOT NULL, \n'
 '\tinput_hash CHAR(64) NOT NULL, \n'
 '\tcontent_hash CHAR(64) NOT NULL, \n'
 '\trule_version VARCHAR(64) NOT NULL, \n'
 '\ttitle VARCHAR(60) NOT NULL, \n'
 '\tdescription TEXT NOT NULL, \n'
 '\tcontent JSONB NOT NULL, \n'
 '\tproposed_price_fen BIGINT NOT NULL, \n'
 '\tminimum_price_fen BIGINT NOT NULL, \n'
 '\tvalidation_status VARCHAR(16) NOT NULL, \n'
 '\tvalidation_result JSONB NOT NULL, \n'
 '\tauthor_type VARCHAR(16) NOT NULL, \n'
 '\tauthor_user_id UUID, \n'
 '\tsummary_mode VARCHAR(16) NOT NULL, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT uq_draft_versions_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_draft_versions_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT ck_draft_versions_input_hash_sha256 CHECK (input_hash IS NULL OR input_hash ~ '
 "'^[0-9a-f]{64}$'), \n"
 '\tCONSTRAINT ck_draft_versions_content_hash_sha256 CHECK (content_hash IS NULL OR content_hash ~ '
 "'^[0-9a-f]{64}$'), \n"
 '\tCONSTRAINT ck_draft_versions_content_structure CHECK (content IS NULL OR jsonb_typeof(content) IN '
 "('object','array')), \n"
 '\tCONSTRAINT ck_draft_versions_validation_result_structure CHECK (validation_result IS NULL OR '
 "jsonb_typeof(validation_result) IN ('object','array')), \n"
 '\tCONSTRAINT uq_draft_versions_draft_version UNIQUE (draft_id, version), \n'
 '\tCONSTRAINT uq_draft_versions_scope_draft_product_version UNIQUE (tenant_id, store_id, source_scope_id, '
 'draft_id, product_id, version), \n'
 '\tCONSTRAINT uq_draft_versions_scope_draft_version_identity UNIQUE (tenant_id, store_id, source_scope_id, '
 'draft_id, version, id, content_hash), \n'
 '\tCONSTRAINT uq_draft_versions_scope_draft_id UNIQUE (tenant_id, store_id, source_scope_id, draft_id, '
 'id), \n'
 '\tCONSTRAINT ck_draft_versions_validation_status CHECK ("validation_status" IN (\'PASSED\', '
 "'FAILED')), \n"
 '\tCONSTRAINT ck_draft_versions_author_type CHECK ("author_type" IN (\'OWNER\', \'AGENT\')), \n'
 '\tCONSTRAINT ck_draft_versions_summary_mode CHECK ("summary_mode" IN (\'TEMPLATE\', \'LLM\', '
 "'OWNER_EDIT')), \n"
 '\tCONSTRAINT ck_draft_versions_version_prices CHECK (version > 0 AND proposed_price_fen > 0 AND '
 'minimum_price_fen > 0), \n'
 '\tCONSTRAINT ck_draft_versions_description CHECK (length(description) <= 4000), \n'
 "\tCONSTRAINT ck_draft_versions_owner_user CHECK (author_type<>'OWNER' OR author_user_id IS NOT NULL), \n"
 "\tCONSTRAINT ck_draft_versions_passed_price CHECK (validation_status<>'PASSED' OR proposed_price_fen >= "
 'minimum_price_fen)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE draft_confirmations (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\tdraft_id UUID NOT NULL, \n'
 '\tdraft_version_id UUID NOT NULL, \n'
 '\tconfirmed_version BIGINT NOT NULL, \n'
 '\tcontent_hash CHAR(64) NOT NULL, \n'
 '\tconfirmed_by UUID NOT NULL, \n'
 '\tconfirmed_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT uq_draft_confirmations_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_draft_confirmations_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT ck_draft_confirmations_content_hash_sha256 CHECK (content_hash IS NULL OR content_hash ~ '
 "'^[0-9a-f]{64}$'), \n"
 '\tCONSTRAINT uq_draft_confirmations_version UNIQUE (draft_version_id), \n'
 '\tCONSTRAINT uq_draft_confirmations_scope_draft_version_id UNIQUE (tenant_id, store_id, source_scope_id, '
 'draft_id, draft_version_id, id), \n'
 '\tCONSTRAINT uq_draft_confirmations_scope_draft_current_id UNIQUE (tenant_id, store_id, source_scope_id, '
 'draft_id, confirmed_version, id), \n'
 '\tCONSTRAINT ck_draft_confirmations_version CHECK (confirmed_version > 0)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE draft_exports (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\tdraft_id UUID NOT NULL, \n'
 '\tdraft_version_id UUID NOT NULL, \n'
 '\tconfirmation_id UUID NOT NULL, \n'
 '\tformat VARCHAR(16) NOT NULL, \n'
 '\tfilename VARCHAR(240) NOT NULL, \n'
 '\tcontent TEXT NOT NULL, \n'
 '\tcontent_sha256 CHAR(64) NOT NULL, \n'
 '\texported_by UUID NOT NULL, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT uq_draft_exports_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_draft_exports_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT ck_draft_exports_content_sha256_sha256 CHECK (content_sha256 IS NULL OR content_sha256 ~ '
 "'^[0-9a-f]{64}$'), \n"
 '\tCONSTRAINT uq_draft_exports_confirmation_format UNIQUE (confirmation_id, format), \n'
 '\tCONSTRAINT ck_draft_exports_format CHECK ("format" IN (\'MARKDOWN_UTF8\')), \n'
 '\tCONSTRAINT ck_draft_exports_content_size CHECK (octet_length(content) <= 131072), \n'
 "\tCONSTRAINT ck_draft_exports_filename_safe CHECK (filename !~ '[/\\\\]' AND filename <> '' AND filename "
 "NOT IN ('.','..'))\n"
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE model_usage (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\ttask_id UUID NOT NULL, \n'
 '\ttask_run_id UUID NOT NULL, \n'
 '\tcall_no INTEGER NOT NULL, \n'
 '\tprovider VARCHAR(120) NOT NULL, \n'
 '\tmodel VARCHAR(120) NOT NULL, \n'
 '\tbudget_business_date DATE NOT NULL, \n'
 '\tstatus VARCHAR(16) NOT NULL, \n'
 '\treserved_input_tokens BIGINT NOT NULL, \n'
 '\treserved_output_tokens BIGINT NOT NULL, \n'
 '\tinput_tokens BIGINT, \n'
 '\toutput_tokens BIGINT, \n'
 '\tusage_source VARCHAR(16) NOT NULL, \n'
 '\treserved_cost_yuan NUMERIC(20, 8), \n'
 '\tactual_cost_yuan NUMERIC(20, 8), \n'
 '\tprice_snapshot JSONB NOT NULL, \n'
 '\tprovider_request_id VARCHAR(128), \n'
 '\tcompleted_at TIMESTAMP WITH TIME ZONE, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_model_usage_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT uq_model_usage_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_model_usage_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT ck_model_usage_price_snapshot_structure CHECK (price_snapshot IS NULL OR '
 "jsonb_typeof(price_snapshot) IN ('object','array')), \n"
 '\tCONSTRAINT uq_model_usage_task_call UNIQUE (task_id, call_no), \n'
 '\tCONSTRAINT ck_model_usage_status CHECK ("status" IN (\'RESERVED\', \'SUCCEEDED\', \'FAILED\', '
 "'UNKNOWN')), \n"
 '\tCONSTRAINT ck_model_usage_usage_source CHECK ("usage_source" IN (\'PROVIDER\', \'ESTIMATED\', '
 "'UNKNOWN')), \n"
 '\tCONSTRAINT ck_model_usage_counts CHECK (call_no BETWEEN 1 AND 2 AND reserved_input_tokens BETWEEN 0 AND '
 '12000 AND reserved_output_tokens BETWEEN 0 AND 2000 AND (input_tokens IS NULL OR input_tokens >= 0) AND '
 '(output_tokens IS NULL OR output_tokens >= 0)), \n'
 '\tCONSTRAINT ck_model_usage_costs CHECK ((reserved_cost_yuan IS NULL OR reserved_cost_yuan >= 0) AND '
 '(actual_cost_yuan IS NULL OR actual_cost_yuan >= 0))\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE audit_logs (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\ttenant_id UUID, \n'
 '\tstore_id UUID, \n'
 '\tsource_scope_id UUID, \n'
 '\tactor_type VARCHAR(16) NOT NULL, \n'
 '\tactor_user_id UUID, \n'
 '\taction VARCHAR(64) NOT NULL, \n'
 '\ttarget_type VARCHAR(64) NOT NULL, \n'
 '\ttarget_id VARCHAR(128), \n'
 '\trequest_id UUID NOT NULL, \n'
 '\tbefore_version BIGINT, \n'
 '\tafter_version BIGINT, \n'
 '\tdetails JSONB NOT NULL, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_audit_logs_details_structure CHECK (details IS NULL OR jsonb_typeof(details) IN '
 "('object','array')), \n"
 '\tCONSTRAINT ck_audit_logs_actor_type CHECK ("actor_type" IN (\'OWNER\', \'ADMIN\', \'AGENT\', \'SYSTEM\', '
 "'ANONYMOUS')), \n"
 '\tCONSTRAINT ck_audit_logs_scope CHECK ((tenant_id IS NULL AND store_id IS NULL AND source_scope_id IS '
 'NULL) OR (tenant_id IS NOT NULL AND store_id IS NOT NULL)), \n'
 "\tCONSTRAINT ck_audit_logs_actor CHECK (actor_type NOT IN ('OWNER','ADMIN') OR actor_user_id IS NOT NULL)\n"
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE idempotency_keys (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsubject_key VARCHAR(160) NOT NULL, \n'
 '\troute_key VARCHAR(240) NOT NULL, \n'
 '\tkey_hash CHAR(64) NOT NULL, \n'
 '\trequest_hash CHAR(64) NOT NULL, \n'
 '\tstate VARCHAR(16) NOT NULL, \n'
 '\tresource_type VARCHAR(64), \n'
 '\tresource_id UUID, \n'
 '\tresponse_status INTEGER, \n'
 '\tresponse_snapshot JSONB, \n'
 '\texpires_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT uq_idempotency_keys_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT ck_idempotency_keys_key_hash_sha256 CHECK (key_hash IS NULL OR key_hash ~ '
 "'^[0-9a-f]{64}$'), \n"
 '\tCONSTRAINT ck_idempotency_keys_request_hash_sha256 CHECK (request_hash IS NULL OR request_hash ~ '
 "'^[0-9a-f]{64}$'), \n"
 '\tCONSTRAINT ck_idempotency_keys_response_snapshot_structure CHECK (response_snapshot IS NULL OR '
 "jsonb_typeof(response_snapshot) IN ('object','array')), \n"
 '\tCONSTRAINT uq_idempotency_keys_request_key UNIQUE (tenant_id, store_id, subject_key, route_key, '
 'key_hash), \n'
 '\tCONSTRAINT ck_idempotency_keys_state CHECK ("state" IN (\'IN_PROGRESS\', \'COMPLETED\')), \n'
 "\tCONSTRAINT ck_idempotency_keys_completed CHECK (state<>'COMPLETED' OR (resource_type IS NOT NULL AND "
 'resource_id IS NOT NULL AND response_status IS NOT NULL AND response_snapshot IS NOT NULL)), \n'
 '\tCONSTRAINT ck_idempotency_keys_expiry CHECK (expires_at > created_at)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE report_schedules (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tschedule_type VARCHAR(32) NOT NULL, \n'
 '\ttimezone VARCHAR(64) NOT NULL, \n'
 "\tlocal_time TIME WITHOUT TIME ZONE DEFAULT '08:30:00' NOT NULL, \n"
 '\tenabled BOOLEAN DEFAULT true NOT NULL, \n'
 '\tlast_evaluated_at TIMESTAMP WITH TIME ZONE, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_report_schedules_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT uq_report_schedules_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_report_schedules_store_type UNIQUE (tenant_id, store_id, schedule_type), \n'
 '\tCONSTRAINT ck_report_schedules_schedule_type CHECK ("schedule_type" IN (\'DAILY_REPORT\')), \n'
 '\tCONSTRAINT ck_report_schedules_timezone CHECK ("timezone" IN (\'Asia/Shanghai\'))\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE schedule_runs (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\tschedule_id UUID NOT NULL, \n'
 '\tbusiness_date DATE NOT NULL, \n'
 '\tschedule_type VARCHAR(32) NOT NULL, \n'
 '\tmode_version BIGINT NOT NULL, \n'
 '\tbinding_version BIGINT NOT NULL, \n'
 '\ttask_id UUID NOT NULL, \n'
 '\tstate VARCHAR(16) NOT NULL, \n'
 '\tplanned_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\tactual_enqueued_at TIMESTAMP WITH TIME ZONE NOT NULL, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_schedule_runs_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT uq_schedule_runs_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_schedule_runs_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT uq_schedule_runs_store_date_type UNIQUE (tenant_id, store_id, business_date, '
 'schedule_type), \n'
 '\tCONSTRAINT ck_schedule_runs_schedule_type CHECK ("schedule_type" IN (\'DAILY_REPORT\')), \n'
 '\tCONSTRAINT ck_schedule_runs_state CHECK ("state" IN (\'QUEUED\', \'RUNNING\', \'DELIVERED\', '
 "'FAILED')), \n"
 '\tCONSTRAINT ck_schedule_runs_versions CHECK (mode_version > 0 AND binding_version > 0)\n'
 ')\n'
 '\n',
 '\n'
 'CREATE TABLE notifications (\n'
 '\tid UUID NOT NULL, \n'
 '\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n'
 '\trow_version BIGINT DEFAULT 1 NOT NULL, \n'
 '\ttenant_id UUID NOT NULL, \n'
 '\tstore_id UUID NOT NULL, \n'
 '\tsource_scope_id UUID NOT NULL, \n'
 '\tschedule_run_id UUID, \n'
 '\trecipient_membership_id UUID NOT NULL, \n'
 '\tnotification_type VARCHAR(32) NOT NULL, \n'
 '\treport_id UUID, \n'
 '\ttask_id UUID NOT NULL, \n'
 '\tdedupe_key VARCHAR(240) NOT NULL, \n'
 '\ttitle VARCHAR(160) NOT NULL, \n'
 '\tread_at TIMESTAMP WITH TIME ZONE, \n'
 '\tPRIMARY KEY (id), \n'
 '\tCONSTRAINT ck_notifications_row_version CHECK (row_version > 0), \n'
 '\tCONSTRAINT uq_notifications_tenant_store_id UNIQUE (tenant_id, store_id, id), \n'
 '\tCONSTRAINT uq_notifications_scope_id UNIQUE (tenant_id, store_id, source_scope_id, id), \n'
 '\tCONSTRAINT uq_notifications_recipient_dedupe UNIQUE (tenant_id, store_id, recipient_membership_id, '
 'dedupe_key), \n'
 '\tCONSTRAINT ck_notifications_notification_type CHECK ("notification_type" IN (\'DAILY_REPORT_READY\', '
 "'DAILY_REPORT_FAILED')), \n"
 "\tCONSTRAINT ck_notifications_ready_report CHECK (notification_type<>'DAILY_REPORT_READY' OR report_id IS "
 'NOT NULL)\n'
 ')\n'
 '\n',
 'ALTER TABLE stores ADD CONSTRAINT fk_stores_tenant FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON '
 'DELETE RESTRICT',
 "CREATE UNIQUE INDEX ix_stores_active_tenant ON stores (tenant_id) WHERE status='ACTIVE'",
 'ALTER TABLE memberships ADD CONSTRAINT fk_memberships_store FOREIGN KEY(tenant_id, store_id) REFERENCES '
 'stores (tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE memberships ADD CONSTRAINT fk_memberships_user FOREIGN KEY(user_id) REFERENCES users (id) ON '
 'DELETE RESTRICT',
 "CREATE UNIQUE INDEX ix_memberships_active_owner ON memberships (tenant_id) WHERE role='OWNER' AND "
 "status='ACTIVE'",
 'ALTER TABLE auth_sessions ADD CONSTRAINT fk_auth_sessions_membership_user FOREIGN KEY(tenant_id, store_id, '
 'user_id, membership_id) REFERENCES memberships (tenant_id, store_id, user_id, id) ON DELETE RESTRICT',
 'ALTER TABLE auth_sessions ADD CONSTRAINT fk_auth_sessions_user FOREIGN KEY(user_id) REFERENCES users (id) '
 'ON DELETE RESTRICT',
 'CREATE INDEX ix_auth_sessions_expires ON auth_sessions (expires_at)',
 'CREATE INDEX ix_auth_sessions_user_revoked ON auth_sessions (user_id, revoked_at)',
 'ALTER TABLE platform_connections ADD CONSTRAINT fk_platform_connections_active_source FOREIGN '
 'KEY(tenant_id, store_id, id, active_source_scope_id) REFERENCES source_scopes (tenant_id, store_id, '
 'connection_id, id) ON DELETE RESTRICT',
 'ALTER TABLE platform_connections ADD CONSTRAINT fk_platform_connections_store FOREIGN KEY(tenant_id, '
 'store_id) REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE source_scopes ADD CONSTRAINT fk_source_scopes_connection_id_t FOREIGN KEY(tenant_id, store_id, '
 'connection_id) REFERENCES platform_connections (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE source_scopes ADD CONSTRAINT fk_source_scopes_store FOREIGN KEY(tenant_id, store_id) '
 'REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE connection_checks ADD CONSTRAINT fk_connection_checks_connection_id_t FOREIGN KEY(tenant_id, '
 'store_id, connection_id) REFERENCES platform_connections (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE connection_checks ADD CONSTRAINT fk_connection_checks_store FOREIGN KEY(tenant_id, store_id) '
 'REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE connection_checks ADD CONSTRAINT fk_connection_checks_task_id_t FOREIGN KEY(tenant_id, '
 'store_id, task_id) REFERENCES tasks (tenant_id, store_id, id) ON DELETE RESTRICT',
 'CREATE INDEX ix_connection_checks_connection_completed ON connection_checks (tenant_id, store_id, '
 'connection_id, completed_at DESC)',
 'ALTER TABLE connection_verifications ADD CONSTRAINT fk_connection_verifications_connection_id_t FOREIGN '
 'KEY(tenant_id, store_id, connection_id) REFERENCES platform_connections (tenant_id, store_id, id) ON '
 'DELETE RESTRICT',
 'ALTER TABLE connection_verifications ADD CONSTRAINT fk_connection_verifications_store FOREIGN '
 'KEY(tenant_id, store_id) REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE connection_verifications ADD CONSTRAINT fk_connection_verifications_supersedes_id_t FOREIGN '
 'KEY(tenant_id, store_id, supersedes_id) REFERENCES connection_verifications (tenant_id, store_id, id) ON '
 'DELETE RESTRICT',
 'ALTER TABLE connection_verifications ADD CONSTRAINT fk_connection_verifications_verified_by FOREIGN '
 'KEY(verified_by) REFERENCES users (id) ON DELETE RESTRICT',
 'CREATE INDEX ix_connection_verifications_connection_verified ON connection_verifications (tenant_id, '
 'store_id, connection_id, verification_type, verified_at DESC)',
 'CREATE INDEX ix_worker_heartbeats_health ON worker_heartbeats (status, heartbeat_at)',
 'ALTER TABLE tasks ADD CONSTRAINT fk_tasks_connection_id_t FOREIGN KEY(tenant_id, store_id, connection_id) '
 'REFERENCES platform_connections (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE tasks ADD CONSTRAINT fk_tasks_lease_owner FOREIGN KEY(lease_owner) REFERENCES '
 'worker_heartbeats (id) ON DELETE RESTRICT',
 'ALTER TABLE tasks ADD CONSTRAINT fk_tasks_parent_task_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, parent_task_id) REFERENCES tasks (tenant_id, store_id, source_scope_id, id) ON DELETE '
 'RESTRICT',
 'ALTER TABLE tasks ADD CONSTRAINT fk_tasks_parent_task_id_t FOREIGN KEY(tenant_id, store_id, '
 'parent_task_id) REFERENCES tasks (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE tasks ADD CONSTRAINT fk_tasks_requested_by FOREIGN KEY(requested_by) REFERENCES users (id) ON '
 'DELETE RESTRICT',
 'ALTER TABLE tasks ADD CONSTRAINT fk_tasks_source FOREIGN KEY(tenant_id, store_id, source_scope_id) '
 'REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE tasks ADD CONSTRAINT fk_tasks_source_connection FOREIGN KEY(tenant_id, store_id, '
 'connection_id, source_scope_id) REFERENCES source_scopes (tenant_id, store_id, connection_id, id) ON '
 'DELETE RESTRICT',
 'ALTER TABLE tasks ADD CONSTRAINT fk_tasks_store FOREIGN KEY(tenant_id, store_id) REFERENCES stores '
 '(tenant_id, id) ON DELETE RESTRICT',
 "CREATE INDEX ix_tasks_expired_lease ON tasks (lease_expires_at) WHERE status='running'",
 "CREATE INDEX ix_tasks_queue ON tasks (not_before, created_at, id) WHERE status='queued'",
 'CREATE INDEX ix_tasks_scope_created ON tasks (tenant_id, store_id, source_scope_id, created_at DESC)',
 'ALTER TABLE task_runs ADD CONSTRAINT fk_task_runs_store FOREIGN KEY(tenant_id, store_id) REFERENCES stores '
 '(tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE task_runs ADD CONSTRAINT fk_task_runs_task_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, task_id) REFERENCES tasks (tenant_id, store_id, source_scope_id, id) ON DELETE RESTRICT',
 'ALTER TABLE task_runs ADD CONSTRAINT fk_task_runs_task_id_t FOREIGN KEY(tenant_id, store_id, task_id) '
 'REFERENCES tasks (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE task_runs ADD CONSTRAINT fk_task_runs_worker FOREIGN KEY(worker_id) REFERENCES '
 'worker_heartbeats (id) ON DELETE RESTRICT',
 'ALTER TABLE task_events ADD CONSTRAINT fk_task_events_store FOREIGN KEY(tenant_id, store_id) REFERENCES '
 'stores (tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE task_events ADD CONSTRAINT fk_task_events_task_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, task_id) REFERENCES tasks (tenant_id, store_id, source_scope_id, id) ON DELETE RESTRICT',
 'ALTER TABLE task_events ADD CONSTRAINT fk_task_events_task_id_t FOREIGN KEY(tenant_id, store_id, task_id) '
 'REFERENCES tasks (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE task_events ADD CONSTRAINT fk_task_events_task_run_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, task_id, task_run_id) REFERENCES task_runs (tenant_id, store_id, source_scope_id, '
 'task_id, id) ON DELETE RESTRICT',
 'ALTER TABLE task_events ADD CONSTRAINT fk_task_events_task_run_id_t FOREIGN KEY(tenant_id, store_id, '
 'task_id, task_run_id) REFERENCES task_runs (tenant_id, store_id, task_id, id) ON DELETE RESTRICT',
 'ALTER TABLE tool_invocations ADD CONSTRAINT fk_tool_invocations_store FOREIGN KEY(tenant_id, store_id) '
 'REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE tool_invocations ADD CONSTRAINT fk_tool_invocations_task_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, task_id) REFERENCES tasks (tenant_id, store_id, source_scope_id, id) ON DELETE RESTRICT',
 'ALTER TABLE tool_invocations ADD CONSTRAINT fk_tool_invocations_task_id_t FOREIGN KEY(tenant_id, store_id, '
 'task_id) REFERENCES tasks (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE tool_invocations ADD CONSTRAINT fk_tool_invocations_task_run_id_s FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id, task_id, task_run_id) REFERENCES task_runs (tenant_id, store_id, '
 'source_scope_id, task_id, id) ON DELETE RESTRICT',
 'ALTER TABLE tool_invocations ADD CONSTRAINT fk_tool_invocations_task_run_id_t FOREIGN KEY(tenant_id, '
 'store_id, task_id, task_run_id) REFERENCES task_runs (tenant_id, store_id, task_id, id) ON DELETE RESTRICT',
 'CREATE INDEX ix_tool_invocations_task_created ON tool_invocations (task_id, created_at)',
 'ALTER TABLE sync_batches ADD CONSTRAINT fk_sync_batches_source FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE sync_batches ADD CONSTRAINT fk_sync_batches_store FOREIGN KEY(tenant_id, store_id) REFERENCES '
 'stores (tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE sync_batches ADD CONSTRAINT fk_sync_batches_task_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, task_id) REFERENCES tasks (tenant_id, store_id, source_scope_id, id) ON DELETE RESTRICT',
 'CREATE INDEX ix_sync_batches_scope_created ON sync_batches (tenant_id, store_id, source_scope_id, '
 'created_at DESC)',
 'ALTER TABLE sync_partitions ADD CONSTRAINT fk_sync_partitions_batch_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, batch_id) REFERENCES sync_batches (tenant_id, store_id, source_scope_id, id) ON DELETE '
 'RESTRICT',
 'ALTER TABLE sync_partitions ADD CONSTRAINT fk_sync_partitions_source FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE sync_partitions ADD CONSTRAINT fk_sync_partitions_store FOREIGN KEY(tenant_id, store_id) '
 'REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE sync_partitions ADD CONSTRAINT fk_sync_partitions_task_run_id_s FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id, task_run_id) REFERENCES task_runs (tenant_id, store_id, source_scope_id, id) ON '
 'DELETE RESTRICT',
 'CREATE UNIQUE INDEX ix_sync_partitions_running_window ON sync_partitions (tenant_id, store_id, '
 "source_scope_id, endpoint, query_basis, window_start, window_end) WHERE status='RUNNING'",
 'ALTER TABLE platform_products ADD CONSTRAINT fk_platform_products_last_seen_batch_id_s FOREIGN '
 'KEY(tenant_id, store_id, source_scope_id, last_seen_batch_id) REFERENCES sync_batches (tenant_id, '
 'store_id, source_scope_id, id) ON DELETE RESTRICT',
 'ALTER TABLE platform_products ADD CONSTRAINT fk_platform_products_source FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE platform_products ADD CONSTRAINT fk_platform_products_store FOREIGN KEY(tenant_id, store_id) '
 'REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'CREATE INDEX ix_platform_products_support_visible ON platform_products (source_scope_id, support_status, '
 'visible)',
 'ALTER TABLE platform_orders ADD CONSTRAINT fk_platform_orders_last_seen_batch_id_s FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id, last_seen_batch_id) REFERENCES sync_batches (tenant_id, store_id, '
 'source_scope_id, id) ON DELETE RESTRICT',
 'ALTER TABLE platform_orders ADD CONSTRAINT fk_platform_orders_source FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE platform_orders ADD CONSTRAINT fk_platform_orders_source_account FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id, merchant_account_id) REFERENCES source_scopes (tenant_id, store_id, id, '
 'order_account_id) ON DELETE RESTRICT',
 'ALTER TABLE platform_orders ADD CONSTRAINT fk_platform_orders_store FOREIGN KEY(tenant_id, store_id) '
 'REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'CREATE INDEX ix_platform_orders_scope_paid ON platform_orders (tenant_id, store_id, source_scope_id, '
 'paid_at)',
 'CREATE INDEX ix_platform_orders_source_updated ON platform_orders (source_scope_id, platform_updated_at)',
 'ALTER TABLE order_items ADD CONSTRAINT fk_order_items_last_seen_batch_id_s FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id, last_seen_batch_id) REFERENCES sync_batches (tenant_id, store_id, '
 'source_scope_id, id) ON DELETE RESTRICT',
 'ALTER TABLE order_items ADD CONSTRAINT fk_order_items_order_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, order_id) REFERENCES platform_orders (tenant_id, store_id, source_scope_id, id) ON DELETE '
 'RESTRICT',
 'ALTER TABLE order_items ADD CONSTRAINT fk_order_items_product_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, product_id) REFERENCES platform_products (tenant_id, store_id, source_scope_id, id) ON '
 'DELETE RESTRICT',
 'ALTER TABLE order_items ADD CONSTRAINT fk_order_items_source FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE order_items ADD CONSTRAINT fk_order_items_store FOREIGN KEY(tenant_id, store_id) REFERENCES '
 'stores (tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE platform_certificates ADD CONSTRAINT fk_platform_certificates_last_seen_batch_id_s FOREIGN '
 'KEY(tenant_id, store_id, source_scope_id, last_seen_batch_id) REFERENCES sync_batches (tenant_id, '
 'store_id, source_scope_id, id) ON DELETE RESTRICT',
 'ALTER TABLE platform_certificates ADD CONSTRAINT fk_platform_certificates_order_id_s FOREIGN '
 'KEY(tenant_id, store_id, source_scope_id, order_id) REFERENCES platform_orders (tenant_id, store_id, '
 'source_scope_id, id) ON DELETE RESTRICT',
 'ALTER TABLE platform_certificates ADD CONSTRAINT fk_platform_certificates_order_item_id_s FOREIGN '
 'KEY(tenant_id, store_id, source_scope_id, order_id, order_item_id) REFERENCES order_items (tenant_id, '
 'store_id, source_scope_id, order_id, id) ON DELETE RESTRICT',
 'ALTER TABLE platform_certificates ADD CONSTRAINT fk_platform_certificates_source FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE platform_certificates ADD CONSTRAINT fk_platform_certificates_store FOREIGN KEY(tenant_id, '
 'store_id) REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'CREATE INDEX ix_platform_certificates_source_order ON platform_certificates (source_scope_id, order_id)',
 'ALTER TABLE verification_records ADD CONSTRAINT fk_verification_records_certificate_id_s FOREIGN '
 'KEY(tenant_id, store_id, source_scope_id, certificate_id) REFERENCES platform_certificates (tenant_id, '
 'store_id, source_scope_id, id) ON DELETE RESTRICT',
 'ALTER TABLE verification_records ADD CONSTRAINT fk_verification_records_last_seen_batch_id_s FOREIGN '
 'KEY(tenant_id, store_id, source_scope_id, last_seen_batch_id) REFERENCES sync_batches (tenant_id, '
 'store_id, source_scope_id, id) ON DELETE RESTRICT',
 'ALTER TABLE verification_records ADD CONSTRAINT fk_verification_records_source FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE verification_records ADD CONSTRAINT fk_verification_records_store FOREIGN KEY(tenant_id, '
 'store_id) REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'CREATE INDEX ix_verification_records_scope_verified ON verification_records (tenant_id, store_id, '
 'source_scope_id, verified_at, effective_status)',
 'ALTER TABLE after_sale_orders ADD CONSTRAINT fk_after_sale_orders_last_seen_batch_id_s FOREIGN '
 'KEY(tenant_id, store_id, source_scope_id, last_seen_batch_id) REFERENCES sync_batches (tenant_id, '
 'store_id, source_scope_id, id) ON DELETE RESTRICT',
 'ALTER TABLE after_sale_orders ADD CONSTRAINT fk_after_sale_orders_order_id_s FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id, order_id) REFERENCES platform_orders (tenant_id, store_id, source_scope_id, id) '
 'ON DELETE RESTRICT',
 'ALTER TABLE after_sale_orders ADD CONSTRAINT fk_after_sale_orders_source FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE after_sale_orders ADD CONSTRAINT fk_after_sale_orders_store FOREIGN KEY(tenant_id, store_id) '
 'REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'CREATE INDEX ix_after_sale_orders_source_completed ON after_sale_orders (source_scope_id, '
 'completed_business_date, normalized_status)',
 'ALTER TABLE refund_items ADD CONSTRAINT fk_refund_items_after_sale_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, after_sale_id) REFERENCES after_sale_orders (tenant_id, store_id, source_scope_id, id) ON '
 'DELETE RESTRICT',
 'ALTER TABLE refund_items ADD CONSTRAINT fk_refund_items_last_seen_batch_id_s FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id, last_seen_batch_id) REFERENCES sync_batches (tenant_id, store_id, '
 'source_scope_id, id) ON DELETE RESTRICT',
 'ALTER TABLE refund_items ADD CONSTRAINT fk_refund_items_source FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE refund_items ADD CONSTRAINT fk_refund_items_store FOREIGN KEY(tenant_id, store_id) REFERENCES '
 'stores (tenant_id, id) ON DELETE RESTRICT',
 'CREATE INDEX ix_refund_items_source_after_sale ON refund_items (source_scope_id, after_sale_id)',
 'ALTER TABLE package_inputs ADD CONSTRAINT fk_package_inputs_confirmed_by FOREIGN KEY(confirmed_by) '
 'REFERENCES users (id) ON DELETE RESTRICT',
 'ALTER TABLE package_inputs ADD CONSTRAINT fk_package_inputs_product_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, product_id) REFERENCES platform_products (tenant_id, store_id, source_scope_id, id) ON '
 'DELETE RESTRICT',
 'ALTER TABLE package_inputs ADD CONSTRAINT fk_package_inputs_source FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE package_inputs ADD CONSTRAINT fk_package_inputs_store FOREIGN KEY(tenant_id, store_id) '
 'REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'CREATE INDEX ix_package_inputs_source_product_version ON package_inputs (source_scope_id, product_id, '
 'input_version DESC)',
 'ALTER TABLE cost_versions ADD CONSTRAINT fk_cost_versions_confirmed_by FOREIGN KEY(confirmed_by) '
 'REFERENCES users (id) ON DELETE RESTRICT',
 'ALTER TABLE cost_versions ADD CONSTRAINT fk_cost_versions_package_input_id_s FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id, product_id, package_input_id) REFERENCES package_inputs (tenant_id, store_id, '
 'source_scope_id, product_id, id) ON DELETE RESTRICT',
 'ALTER TABLE cost_versions ADD CONSTRAINT fk_cost_versions_product_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, product_id) REFERENCES platform_products (tenant_id, store_id, source_scope_id, id) ON '
 'DELETE RESTRICT',
 'ALTER TABLE cost_versions ADD CONSTRAINT fk_cost_versions_source FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE cost_versions ADD CONSTRAINT fk_cost_versions_store FOREIGN KEY(tenant_id, store_id) '
 'REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'CREATE INDEX ix_cost_versions_source_product_version ON cost_versions (source_scope_id, product_id, '
 'cost_version DESC)',
 'ALTER TABLE daily_reports ADD CONSTRAINT fk_daily_reports_source FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE daily_reports ADD CONSTRAINT fk_daily_reports_store FOREIGN KEY(tenant_id, store_id) '
 'REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE daily_reports ADD CONSTRAINT fk_daily_reports_task_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, task_id) REFERENCES tasks (tenant_id, store_id, source_scope_id, id) ON DELETE RESTRICT',
 'ALTER TABLE package_drafts ADD CONSTRAINT fk_package_drafts_current_confirmation FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id, id, current_version, current_confirmation_id) REFERENCES draft_confirmations '
 '(tenant_id, store_id, source_scope_id, draft_id, confirmed_version, id) ON DELETE RESTRICT DEFERRABLE '
 'INITIALLY DEFERRED',
 'ALTER TABLE package_drafts ADD CONSTRAINT fk_package_drafts_current_version FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id, id, product_id, current_version) REFERENCES draft_versions (tenant_id, '
 'store_id, source_scope_id, draft_id, product_id, version) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED',
 'ALTER TABLE package_drafts ADD CONSTRAINT fk_package_drafts_origin_task_id_s FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id, origin_task_id) REFERENCES tasks (tenant_id, store_id, source_scope_id, id) ON '
 'DELETE RESTRICT',
 'ALTER TABLE package_drafts ADD CONSTRAINT fk_package_drafts_product_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, product_id) REFERENCES platform_products (tenant_id, store_id, source_scope_id, id) ON '
 'DELETE RESTRICT',
 'ALTER TABLE package_drafts ADD CONSTRAINT fk_package_drafts_source FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE package_drafts ADD CONSTRAINT fk_package_drafts_store FOREIGN KEY(tenant_id, store_id) '
 'REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'CREATE INDEX ix_package_drafts_source_product_updated ON package_drafts (source_scope_id, product_id, '
 'updated_at DESC)',
 'ALTER TABLE draft_versions ADD CONSTRAINT fk_draft_versions_author_user FOREIGN KEY(author_user_id) '
 'REFERENCES users (id) ON DELETE RESTRICT',
 'ALTER TABLE draft_versions ADD CONSTRAINT fk_draft_versions_cost_version_id_s FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id, product_id, package_input_id, cost_version_id) REFERENCES cost_versions '
 '(tenant_id, store_id, source_scope_id, product_id, package_input_id, id) ON DELETE RESTRICT',
 'ALTER TABLE draft_versions ADD CONSTRAINT fk_draft_versions_draft_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, product_id, draft_id) REFERENCES package_drafts (tenant_id, store_id, source_scope_id, '
 'product_id, id) ON DELETE RESTRICT',
 'ALTER TABLE draft_versions ADD CONSTRAINT fk_draft_versions_package_input_id_s FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id, product_id, package_input_id) REFERENCES package_inputs (tenant_id, store_id, '
 'source_scope_id, product_id, id) ON DELETE RESTRICT',
 'ALTER TABLE draft_versions ADD CONSTRAINT fk_draft_versions_product_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, product_id) REFERENCES platform_products (tenant_id, store_id, source_scope_id, id) ON '
 'DELETE RESTRICT',
 'ALTER TABLE draft_versions ADD CONSTRAINT fk_draft_versions_source FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE draft_versions ADD CONSTRAINT fk_draft_versions_store FOREIGN KEY(tenant_id, store_id) '
 'REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE draft_confirmations ADD CONSTRAINT fk_draft_confirmations_confirmed_by FOREIGN '
 'KEY(confirmed_by) REFERENCES users (id) ON DELETE RESTRICT',
 'ALTER TABLE draft_confirmations ADD CONSTRAINT fk_draft_confirmations_draft_id_s FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id, draft_id) REFERENCES package_drafts (tenant_id, store_id, source_scope_id, id) '
 'ON DELETE RESTRICT',
 'ALTER TABLE draft_confirmations ADD CONSTRAINT fk_draft_confirmations_source FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE draft_confirmations ADD CONSTRAINT fk_draft_confirmations_store FOREIGN KEY(tenant_id, '
 'store_id) REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE draft_confirmations ADD CONSTRAINT fk_draft_confirmations_version_content FOREIGN '
 'KEY(tenant_id, store_id, source_scope_id, draft_id, confirmed_version, draft_version_id, content_hash) '
 'REFERENCES draft_versions (tenant_id, store_id, source_scope_id, draft_id, version, id, content_hash) ON '
 'DELETE RESTRICT',
 'ALTER TABLE draft_exports ADD CONSTRAINT fk_draft_exports_confirmation_id_s FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id, draft_id, draft_version_id, confirmation_id) REFERENCES draft_confirmations '
 '(tenant_id, store_id, source_scope_id, draft_id, draft_version_id, id) ON DELETE RESTRICT',
 'ALTER TABLE draft_exports ADD CONSTRAINT fk_draft_exports_draft_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, draft_id) REFERENCES package_drafts (tenant_id, store_id, source_scope_id, id) ON DELETE '
 'RESTRICT',
 'ALTER TABLE draft_exports ADD CONSTRAINT fk_draft_exports_draft_version_id_s FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id, draft_id, draft_version_id) REFERENCES draft_versions (tenant_id, store_id, '
 'source_scope_id, draft_id, id) ON DELETE RESTRICT',
 'ALTER TABLE draft_exports ADD CONSTRAINT fk_draft_exports_exported_by FOREIGN KEY(exported_by) REFERENCES '
 'users (id) ON DELETE RESTRICT',
 'ALTER TABLE draft_exports ADD CONSTRAINT fk_draft_exports_source FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE draft_exports ADD CONSTRAINT fk_draft_exports_store FOREIGN KEY(tenant_id, store_id) '
 'REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE model_usage ADD CONSTRAINT fk_model_usage_source FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE model_usage ADD CONSTRAINT fk_model_usage_store FOREIGN KEY(tenant_id, store_id) REFERENCES '
 'stores (tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE model_usage ADD CONSTRAINT fk_model_usage_task_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, task_id) REFERENCES tasks (tenant_id, store_id, source_scope_id, id) ON DELETE RESTRICT',
 'ALTER TABLE model_usage ADD CONSTRAINT fk_model_usage_task_run_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, task_id, task_run_id) REFERENCES task_runs (tenant_id, store_id, source_scope_id, '
 'task_id, id) ON DELETE RESTRICT',
 'CREATE INDEX ix_model_usage_store_budget ON model_usage (tenant_id, store_id, budget_business_date, '
 'status)',
 'ALTER TABLE audit_logs ADD CONSTRAINT fk_audit_logs_actor FOREIGN KEY(actor_user_id) REFERENCES users (id) '
 'ON DELETE RESTRICT',
 'ALTER TABLE audit_logs ADD CONSTRAINT fk_audit_logs_source FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE audit_logs ADD CONSTRAINT fk_audit_logs_store FOREIGN KEY(tenant_id, store_id) REFERENCES '
 'stores (tenant_id, id) ON DELETE RESTRICT',
 'CREATE INDEX ix_audit_logs_request ON audit_logs (request_id)',
 'CREATE INDEX ix_audit_logs_store_created ON audit_logs (tenant_id, store_id, created_at DESC)',
 'ALTER TABLE idempotency_keys ADD CONSTRAINT fk_idempotency_keys_store FOREIGN KEY(tenant_id, store_id) '
 'REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'CREATE INDEX ix_idempotency_keys_expires ON idempotency_keys (expires_at)',
 'ALTER TABLE report_schedules ADD CONSTRAINT fk_report_schedules_store FOREIGN KEY(tenant_id, store_id) '
 'REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE schedule_runs ADD CONSTRAINT fk_schedule_runs_schedule_id_t FOREIGN KEY(tenant_id, store_id, '
 'schedule_id) REFERENCES report_schedules (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE schedule_runs ADD CONSTRAINT fk_schedule_runs_source FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE schedule_runs ADD CONSTRAINT fk_schedule_runs_store FOREIGN KEY(tenant_id, store_id) '
 'REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE schedule_runs ADD CONSTRAINT fk_schedule_runs_task_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, task_id) REFERENCES tasks (tenant_id, store_id, source_scope_id, id) ON DELETE RESTRICT',
 'ALTER TABLE notifications ADD CONSTRAINT fk_notifications_recipient_membership_id_t FOREIGN KEY(tenant_id, '
 'store_id, recipient_membership_id) REFERENCES memberships (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE notifications ADD CONSTRAINT fk_notifications_report_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, report_id) REFERENCES daily_reports (tenant_id, store_id, source_scope_id, id) ON DELETE '
 'RESTRICT',
 'ALTER TABLE notifications ADD CONSTRAINT fk_notifications_schedule_run_id_s FOREIGN KEY(tenant_id, '
 'store_id, source_scope_id, schedule_run_id) REFERENCES schedule_runs (tenant_id, store_id, '
 'source_scope_id, id) ON DELETE RESTRICT',
 'ALTER TABLE notifications ADD CONSTRAINT fk_notifications_source FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id) REFERENCES source_scopes (tenant_id, store_id, id) ON DELETE RESTRICT',
 'ALTER TABLE notifications ADD CONSTRAINT fk_notifications_store FOREIGN KEY(tenant_id, store_id) '
 'REFERENCES stores (tenant_id, id) ON DELETE RESTRICT',
 'ALTER TABLE notifications ADD CONSTRAINT fk_notifications_task_id_s FOREIGN KEY(tenant_id, store_id, '
 'source_scope_id, task_id) REFERENCES tasks (tenant_id, store_id, source_scope_id, id) ON DELETE RESTRICT',
 'CREATE INDEX ix_notifications_recipient_unread ON notifications (recipient_membership_id, read_at, '
 'created_at DESC)',
 'CREATE FUNCTION zzg_reject_snapshot_update() RETURNS trigger LANGUAGE plpgsql AS $$\n'
 'BEGIN\n'
 '  IF NEW IS DISTINCT FROM OLD THEN\n'
 "    RAISE EXCEPTION '% is immutable; create a new version', TG_TABLE_NAME USING ERRCODE='23514';\n"
 '  END IF;\n'
 '  RETURN NEW;\n'
 'END $$',
 'CREATE TRIGGER tr_source_scopes_immutable BEFORE UPDATE ON source_scopes FOR EACH ROW EXECUTE FUNCTION '
 'zzg_reject_snapshot_update()',
 'CREATE TRIGGER tr_connection_checks_immutable BEFORE UPDATE ON connection_checks FOR EACH ROW EXECUTE '
 'FUNCTION zzg_reject_snapshot_update()',
 'CREATE TRIGGER tr_connection_verifications_immutable BEFORE UPDATE ON connection_verifications FOR EACH '
 'ROW EXECUTE FUNCTION zzg_reject_snapshot_update()',
 'CREATE TRIGGER tr_package_inputs_immutable BEFORE UPDATE ON package_inputs FOR EACH ROW EXECUTE FUNCTION '
 'zzg_reject_snapshot_update()',
 'CREATE TRIGGER tr_cost_versions_immutable BEFORE UPDATE ON cost_versions FOR EACH ROW EXECUTE FUNCTION '
 'zzg_reject_snapshot_update()',
 'CREATE TRIGGER tr_daily_reports_immutable BEFORE UPDATE ON daily_reports FOR EACH ROW EXECUTE FUNCTION '
 'zzg_reject_snapshot_update()',
 'CREATE TRIGGER tr_draft_versions_immutable BEFORE UPDATE ON draft_versions FOR EACH ROW EXECUTE FUNCTION '
 'zzg_reject_snapshot_update()',
 'CREATE TRIGGER tr_draft_confirmations_immutable BEFORE UPDATE ON draft_confirmations FOR EACH ROW EXECUTE '
 'FUNCTION zzg_reject_snapshot_update()',
 'CREATE TRIGGER tr_draft_exports_immutable BEFORE UPDATE ON draft_exports FOR EACH ROW EXECUTE FUNCTION '
 'zzg_reject_snapshot_update()',
 'CREATE TRIGGER tr_audit_logs_immutable BEFORE UPDATE ON audit_logs FOR EACH ROW EXECUTE FUNCTION '
 'zzg_reject_snapshot_update()',
 'CREATE FUNCTION zzg_protect_task_identity() RETURNS trigger LANGUAGE plpgsql AS $$\n'
 'BEGIN\n'
 '  IF '
 'ROW(NEW.tenant_id,NEW.store_id,NEW.source_scope_id,NEW.connection_id,NEW.binding_version,NEW.mode_version,NEW.task_type)\n'
 '      IS DISTINCT FROM '
 'ROW(OLD.tenant_id,OLD.store_id,OLD.source_scope_id,OLD.connection_id,OLD.binding_version,OLD.mode_version,OLD.task_type) '
 'THEN\n'
 "    RAISE EXCEPTION 'task scope and locked versions are immutable' USING ERRCODE='23514';\n"
 '  END IF;\n'
 '  RETURN NEW;\n'
 'END $$',
 'CREATE TRIGGER tr_tasks_identity BEFORE UPDATE ON tasks FOR EACH ROW EXECUTE FUNCTION '
 'zzg_protect_task_identity()',
 'CREATE FUNCTION zzg_check_nullable_task_scope() RETURNS trigger LANGUAGE plpgsql AS $$\n'
 'DECLARE expected_source uuid;\n'
 'BEGIN\n'
 '  SELECT source_scope_id INTO expected_source FROM tasks\n'
 '    WHERE id=NEW.task_id AND tenant_id=NEW.tenant_id AND store_id=NEW.store_id;\n'
 '  IF FOUND AND expected_source IS DISTINCT FROM NEW.source_scope_id THEN\n'
 "    RAISE EXCEPTION 'task source must match exactly, including NULL' USING ERRCODE='23514';\n"
 '  END IF;\n'
 '  RETURN NEW;\n'
 'END $$',
 'CREATE FUNCTION zzg_check_parent_task_scope() RETURNS trigger LANGUAGE plpgsql AS $$\n'
 'DECLARE expected_source uuid;\n'
 'BEGIN\n'
 '  IF NEW.parent_task_id IS NOT NULL THEN\n'
 '    SELECT source_scope_id INTO expected_source FROM tasks\n'
 '      WHERE id=NEW.parent_task_id AND tenant_id=NEW.tenant_id AND store_id=NEW.store_id;\n'
 '    IF FOUND AND expected_source IS DISTINCT FROM NEW.source_scope_id THEN\n'
 "      RAISE EXCEPTION 'parent task source must match exactly' USING ERRCODE='23514';\n"
 '    END IF;\n'
 '  END IF;\n'
 '  RETURN NEW;\n'
 'END $$',
 'CREATE TRIGGER tr_tasks_parent_scope BEFORE INSERT OR UPDATE ON tasks FOR EACH ROW EXECUTE FUNCTION '
 'zzg_check_parent_task_scope()',
 'CREATE FUNCTION zzg_check_partition_task() RETURNS trigger LANGUAGE plpgsql AS $$\n'
 'DECLARE batch_task uuid; run_task uuid; run_lease bigint;\n'
 'BEGIN\n'
 '  IF NEW.task_run_id IS NOT NULL THEN\n'
 '    SELECT task_id INTO batch_task FROM sync_batches WHERE id=NEW.batch_id;\n'
 '    SELECT task_id, lease_version INTO run_task,run_lease FROM task_runs WHERE id=NEW.task_run_id;\n'
 '    IF batch_task IS DISTINCT FROM run_task OR NEW.lease_version IS DISTINCT FROM run_lease THEN\n'
 "      RAISE EXCEPTION 'partition run must belong to its batch task and lease' USING ERRCODE='23514';\n"
 '    END IF;\n'
 '  END IF;\n'
 '  RETURN NEW;\n'
 'END $$',
 'CREATE TRIGGER tr_sync_partitions_task BEFORE INSERT OR UPDATE ON sync_partitions FOR EACH ROW EXECUTE '
 'FUNCTION zzg_check_partition_task()',
 'CREATE FUNCTION zzg_check_confirmation_validation() RETURNS trigger LANGUAGE plpgsql AS $$\n'
 'DECLARE verdict varchar; current_number bigint;\n'
 'BEGIN\n'
 '  SELECT validation_status INTO verdict FROM draft_versions WHERE id=NEW.draft_version_id;\n'
 '  SELECT current_version INTO current_number FROM package_drafts WHERE id=NEW.draft_id;\n'
 "  IF verdict IS DISTINCT FROM 'PASSED' OR current_number IS DISTINCT FROM NEW.confirmed_version THEN\n"
 "    RAISE EXCEPTION 'only the current passed draft version may be confirmed' USING ERRCODE='23514';\n"
 '  END IF;\n'
 '  RETURN NEW;\n'
 'END $$',
 'CREATE TRIGGER tr_draft_confirmations_valid BEFORE INSERT ON draft_confirmations FOR EACH ROW EXECUTE '
 'FUNCTION zzg_check_confirmation_validation()',
 'CREATE TRIGGER tr_task_runs_task_scope BEFORE INSERT OR UPDATE ON task_runs FOR EACH ROW EXECUTE FUNCTION '
 'zzg_check_nullable_task_scope()',
 'CREATE TRIGGER tr_task_events_task_scope BEFORE INSERT OR UPDATE ON task_events FOR EACH ROW EXECUTE '
 'FUNCTION zzg_check_nullable_task_scope()',
 'CREATE TRIGGER tr_tool_invocations_task_scope BEFORE INSERT OR UPDATE ON tool_invocations FOR EACH ROW '
 'EXECUTE FUNCTION zzg_check_nullable_task_scope()')

DOWNGRADE_SQL = ('DROP TRIGGER tr_source_scopes_immutable ON source_scopes',
 'DROP TRIGGER tr_connection_checks_immutable ON connection_checks',
 'DROP TRIGGER tr_connection_verifications_immutable ON connection_verifications',
 'DROP TRIGGER tr_package_inputs_immutable ON package_inputs',
 'DROP TRIGGER tr_cost_versions_immutable ON cost_versions',
 'DROP TRIGGER tr_daily_reports_immutable ON daily_reports',
 'DROP TRIGGER tr_draft_versions_immutable ON draft_versions',
 'DROP TRIGGER tr_draft_confirmations_immutable ON draft_confirmations',
 'DROP TRIGGER tr_draft_exports_immutable ON draft_exports',
 'DROP TRIGGER tr_audit_logs_immutable ON audit_logs',
 'DROP TRIGGER tr_task_runs_task_scope ON task_runs',
 'DROP TRIGGER tr_task_events_task_scope ON task_events',
 'DROP TRIGGER tr_tool_invocations_task_scope ON tool_invocations',
 'DROP TRIGGER tr_tasks_identity ON tasks',
 'DROP TRIGGER tr_tasks_parent_scope ON tasks',
 'DROP TRIGGER tr_sync_partitions_task ON sync_partitions',
 'DROP TRIGGER tr_draft_confirmations_valid ON draft_confirmations',
 'DROP FUNCTION zzg_reject_snapshot_update()',
 'DROP FUNCTION zzg_protect_task_identity()',
 'DROP FUNCTION zzg_check_nullable_task_scope()',
 'DROP FUNCTION zzg_check_parent_task_scope()',
 'DROP FUNCTION zzg_check_partition_task()',
 'DROP FUNCTION zzg_check_confirmation_validation()',
 'ALTER TABLE stores DROP CONSTRAINT "fk_stores_tenant"',
 'ALTER TABLE memberships DROP CONSTRAINT "fk_memberships_store"',
 'ALTER TABLE memberships DROP CONSTRAINT "fk_memberships_user"',
 'ALTER TABLE auth_sessions DROP CONSTRAINT "fk_auth_sessions_membership_user"',
 'ALTER TABLE auth_sessions DROP CONSTRAINT "fk_auth_sessions_user"',
 'ALTER TABLE platform_connections DROP CONSTRAINT "fk_platform_connections_active_source"',
 'ALTER TABLE platform_connections DROP CONSTRAINT "fk_platform_connections_store"',
 'ALTER TABLE source_scopes DROP CONSTRAINT "fk_source_scopes_connection_id_t"',
 'ALTER TABLE source_scopes DROP CONSTRAINT "fk_source_scopes_store"',
 'ALTER TABLE connection_checks DROP CONSTRAINT "fk_connection_checks_connection_id_t"',
 'ALTER TABLE connection_checks DROP CONSTRAINT "fk_connection_checks_store"',
 'ALTER TABLE connection_checks DROP CONSTRAINT "fk_connection_checks_task_id_t"',
 'ALTER TABLE connection_verifications DROP CONSTRAINT "fk_connection_verifications_connection_id_t"',
 'ALTER TABLE connection_verifications DROP CONSTRAINT "fk_connection_verifications_store"',
 'ALTER TABLE connection_verifications DROP CONSTRAINT "fk_connection_verifications_supersedes_id_t"',
 'ALTER TABLE connection_verifications DROP CONSTRAINT "fk_connection_verifications_verified_by"',
 'ALTER TABLE tasks DROP CONSTRAINT "fk_tasks_connection_id_t"',
 'ALTER TABLE tasks DROP CONSTRAINT "fk_tasks_lease_owner"',
 'ALTER TABLE tasks DROP CONSTRAINT "fk_tasks_parent_task_id_s"',
 'ALTER TABLE tasks DROP CONSTRAINT "fk_tasks_parent_task_id_t"',
 'ALTER TABLE tasks DROP CONSTRAINT "fk_tasks_requested_by"',
 'ALTER TABLE tasks DROP CONSTRAINT "fk_tasks_source"',
 'ALTER TABLE tasks DROP CONSTRAINT "fk_tasks_source_connection"',
 'ALTER TABLE tasks DROP CONSTRAINT "fk_tasks_store"',
 'ALTER TABLE task_runs DROP CONSTRAINT "fk_task_runs_store"',
 'ALTER TABLE task_runs DROP CONSTRAINT "fk_task_runs_task_id_s"',
 'ALTER TABLE task_runs DROP CONSTRAINT "fk_task_runs_task_id_t"',
 'ALTER TABLE task_runs DROP CONSTRAINT "fk_task_runs_worker"',
 'ALTER TABLE task_events DROP CONSTRAINT "fk_task_events_store"',
 'ALTER TABLE task_events DROP CONSTRAINT "fk_task_events_task_id_s"',
 'ALTER TABLE task_events DROP CONSTRAINT "fk_task_events_task_id_t"',
 'ALTER TABLE task_events DROP CONSTRAINT "fk_task_events_task_run_id_s"',
 'ALTER TABLE task_events DROP CONSTRAINT "fk_task_events_task_run_id_t"',
 'ALTER TABLE tool_invocations DROP CONSTRAINT "fk_tool_invocations_store"',
 'ALTER TABLE tool_invocations DROP CONSTRAINT "fk_tool_invocations_task_id_s"',
 'ALTER TABLE tool_invocations DROP CONSTRAINT "fk_tool_invocations_task_id_t"',
 'ALTER TABLE tool_invocations DROP CONSTRAINT "fk_tool_invocations_task_run_id_s"',
 'ALTER TABLE tool_invocations DROP CONSTRAINT "fk_tool_invocations_task_run_id_t"',
 'ALTER TABLE sync_batches DROP CONSTRAINT "fk_sync_batches_source"',
 'ALTER TABLE sync_batches DROP CONSTRAINT "fk_sync_batches_store"',
 'ALTER TABLE sync_batches DROP CONSTRAINT "fk_sync_batches_task_id_s"',
 'ALTER TABLE sync_partitions DROP CONSTRAINT "fk_sync_partitions_batch_id_s"',
 'ALTER TABLE sync_partitions DROP CONSTRAINT "fk_sync_partitions_source"',
 'ALTER TABLE sync_partitions DROP CONSTRAINT "fk_sync_partitions_store"',
 'ALTER TABLE sync_partitions DROP CONSTRAINT "fk_sync_partitions_task_run_id_s"',
 'ALTER TABLE platform_products DROP CONSTRAINT "fk_platform_products_last_seen_batch_id_s"',
 'ALTER TABLE platform_products DROP CONSTRAINT "fk_platform_products_source"',
 'ALTER TABLE platform_products DROP CONSTRAINT "fk_platform_products_store"',
 'ALTER TABLE platform_orders DROP CONSTRAINT "fk_platform_orders_last_seen_batch_id_s"',
 'ALTER TABLE platform_orders DROP CONSTRAINT "fk_platform_orders_source"',
 'ALTER TABLE platform_orders DROP CONSTRAINT "fk_platform_orders_source_account"',
 'ALTER TABLE platform_orders DROP CONSTRAINT "fk_platform_orders_store"',
 'ALTER TABLE order_items DROP CONSTRAINT "fk_order_items_last_seen_batch_id_s"',
 'ALTER TABLE order_items DROP CONSTRAINT "fk_order_items_order_id_s"',
 'ALTER TABLE order_items DROP CONSTRAINT "fk_order_items_product_id_s"',
 'ALTER TABLE order_items DROP CONSTRAINT "fk_order_items_source"',
 'ALTER TABLE order_items DROP CONSTRAINT "fk_order_items_store"',
 'ALTER TABLE platform_certificates DROP CONSTRAINT "fk_platform_certificates_last_seen_batch_id_s"',
 'ALTER TABLE platform_certificates DROP CONSTRAINT "fk_platform_certificates_order_id_s"',
 'ALTER TABLE platform_certificates DROP CONSTRAINT "fk_platform_certificates_order_item_id_s"',
 'ALTER TABLE platform_certificates DROP CONSTRAINT "fk_platform_certificates_source"',
 'ALTER TABLE platform_certificates DROP CONSTRAINT "fk_platform_certificates_store"',
 'ALTER TABLE verification_records DROP CONSTRAINT "fk_verification_records_certificate_id_s"',
 'ALTER TABLE verification_records DROP CONSTRAINT "fk_verification_records_last_seen_batch_id_s"',
 'ALTER TABLE verification_records DROP CONSTRAINT "fk_verification_records_source"',
 'ALTER TABLE verification_records DROP CONSTRAINT "fk_verification_records_store"',
 'ALTER TABLE after_sale_orders DROP CONSTRAINT "fk_after_sale_orders_last_seen_batch_id_s"',
 'ALTER TABLE after_sale_orders DROP CONSTRAINT "fk_after_sale_orders_order_id_s"',
 'ALTER TABLE after_sale_orders DROP CONSTRAINT "fk_after_sale_orders_source"',
 'ALTER TABLE after_sale_orders DROP CONSTRAINT "fk_after_sale_orders_store"',
 'ALTER TABLE refund_items DROP CONSTRAINT "fk_refund_items_after_sale_id_s"',
 'ALTER TABLE refund_items DROP CONSTRAINT "fk_refund_items_last_seen_batch_id_s"',
 'ALTER TABLE refund_items DROP CONSTRAINT "fk_refund_items_source"',
 'ALTER TABLE refund_items DROP CONSTRAINT "fk_refund_items_store"',
 'ALTER TABLE package_inputs DROP CONSTRAINT "fk_package_inputs_confirmed_by"',
 'ALTER TABLE package_inputs DROP CONSTRAINT "fk_package_inputs_product_id_s"',
 'ALTER TABLE package_inputs DROP CONSTRAINT "fk_package_inputs_source"',
 'ALTER TABLE package_inputs DROP CONSTRAINT "fk_package_inputs_store"',
 'ALTER TABLE cost_versions DROP CONSTRAINT "fk_cost_versions_confirmed_by"',
 'ALTER TABLE cost_versions DROP CONSTRAINT "fk_cost_versions_package_input_id_s"',
 'ALTER TABLE cost_versions DROP CONSTRAINT "fk_cost_versions_product_id_s"',
 'ALTER TABLE cost_versions DROP CONSTRAINT "fk_cost_versions_source"',
 'ALTER TABLE cost_versions DROP CONSTRAINT "fk_cost_versions_store"',
 'ALTER TABLE daily_reports DROP CONSTRAINT "fk_daily_reports_source"',
 'ALTER TABLE daily_reports DROP CONSTRAINT "fk_daily_reports_store"',
 'ALTER TABLE daily_reports DROP CONSTRAINT "fk_daily_reports_task_id_s"',
 'ALTER TABLE package_drafts DROP CONSTRAINT "fk_package_drafts_current_confirmation"',
 'ALTER TABLE package_drafts DROP CONSTRAINT "fk_package_drafts_current_version"',
 'ALTER TABLE package_drafts DROP CONSTRAINT "fk_package_drafts_origin_task_id_s"',
 'ALTER TABLE package_drafts DROP CONSTRAINT "fk_package_drafts_product_id_s"',
 'ALTER TABLE package_drafts DROP CONSTRAINT "fk_package_drafts_source"',
 'ALTER TABLE package_drafts DROP CONSTRAINT "fk_package_drafts_store"',
 'ALTER TABLE draft_versions DROP CONSTRAINT "fk_draft_versions_author_user"',
 'ALTER TABLE draft_versions DROP CONSTRAINT "fk_draft_versions_cost_version_id_s"',
 'ALTER TABLE draft_versions DROP CONSTRAINT "fk_draft_versions_draft_id_s"',
 'ALTER TABLE draft_versions DROP CONSTRAINT "fk_draft_versions_package_input_id_s"',
 'ALTER TABLE draft_versions DROP CONSTRAINT "fk_draft_versions_product_id_s"',
 'ALTER TABLE draft_versions DROP CONSTRAINT "fk_draft_versions_source"',
 'ALTER TABLE draft_versions DROP CONSTRAINT "fk_draft_versions_store"',
 'ALTER TABLE draft_confirmations DROP CONSTRAINT "fk_draft_confirmations_confirmed_by"',
 'ALTER TABLE draft_confirmations DROP CONSTRAINT "fk_draft_confirmations_draft_id_s"',
 'ALTER TABLE draft_confirmations DROP CONSTRAINT "fk_draft_confirmations_source"',
 'ALTER TABLE draft_confirmations DROP CONSTRAINT "fk_draft_confirmations_store"',
 'ALTER TABLE draft_confirmations DROP CONSTRAINT "fk_draft_confirmations_version_content"',
 'ALTER TABLE draft_exports DROP CONSTRAINT "fk_draft_exports_confirmation_id_s"',
 'ALTER TABLE draft_exports DROP CONSTRAINT "fk_draft_exports_draft_id_s"',
 'ALTER TABLE draft_exports DROP CONSTRAINT "fk_draft_exports_draft_version_id_s"',
 'ALTER TABLE draft_exports DROP CONSTRAINT "fk_draft_exports_exported_by"',
 'ALTER TABLE draft_exports DROP CONSTRAINT "fk_draft_exports_source"',
 'ALTER TABLE draft_exports DROP CONSTRAINT "fk_draft_exports_store"',
 'ALTER TABLE model_usage DROP CONSTRAINT "fk_model_usage_source"',
 'ALTER TABLE model_usage DROP CONSTRAINT "fk_model_usage_store"',
 'ALTER TABLE model_usage DROP CONSTRAINT "fk_model_usage_task_id_s"',
 'ALTER TABLE model_usage DROP CONSTRAINT "fk_model_usage_task_run_id_s"',
 'ALTER TABLE audit_logs DROP CONSTRAINT "fk_audit_logs_actor"',
 'ALTER TABLE audit_logs DROP CONSTRAINT "fk_audit_logs_source"',
 'ALTER TABLE audit_logs DROP CONSTRAINT "fk_audit_logs_store"',
 'ALTER TABLE idempotency_keys DROP CONSTRAINT "fk_idempotency_keys_store"',
 'ALTER TABLE report_schedules DROP CONSTRAINT "fk_report_schedules_store"',
 'ALTER TABLE schedule_runs DROP CONSTRAINT "fk_schedule_runs_schedule_id_t"',
 'ALTER TABLE schedule_runs DROP CONSTRAINT "fk_schedule_runs_source"',
 'ALTER TABLE schedule_runs DROP CONSTRAINT "fk_schedule_runs_store"',
 'ALTER TABLE schedule_runs DROP CONSTRAINT "fk_schedule_runs_task_id_s"',
 'ALTER TABLE notifications DROP CONSTRAINT "fk_notifications_recipient_membership_id_t"',
 'ALTER TABLE notifications DROP CONSTRAINT "fk_notifications_report_id_s"',
 'ALTER TABLE notifications DROP CONSTRAINT "fk_notifications_schedule_run_id_s"',
 'ALTER TABLE notifications DROP CONSTRAINT "fk_notifications_source"',
 'ALTER TABLE notifications DROP CONSTRAINT "fk_notifications_store"',
 'ALTER TABLE notifications DROP CONSTRAINT "fk_notifications_task_id_s"',
 'DROP TABLE notifications',
 'DROP TABLE schedule_runs',
 'DROP TABLE report_schedules',
 'DROP TABLE idempotency_keys',
 'DROP TABLE audit_logs',
 'DROP TABLE model_usage',
 'DROP TABLE draft_exports',
 'DROP TABLE draft_confirmations',
 'DROP TABLE draft_versions',
 'DROP TABLE package_drafts',
 'DROP TABLE daily_reports',
 'DROP TABLE cost_versions',
 'DROP TABLE package_inputs',
 'DROP TABLE refund_items',
 'DROP TABLE after_sale_orders',
 'DROP TABLE verification_records',
 'DROP TABLE platform_certificates',
 'DROP TABLE order_items',
 'DROP TABLE platform_orders',
 'DROP TABLE platform_products',
 'DROP TABLE sync_partitions',
 'DROP TABLE sync_batches',
 'DROP TABLE tool_invocations',
 'DROP TABLE task_events',
 'DROP TABLE task_runs',
 'DROP TABLE worker_heartbeats',
 'DROP TABLE connection_verifications',
 'DROP TABLE connection_checks',
 'DROP TABLE source_scopes',
 'DROP TABLE platform_connections',
 'DROP TABLE auth_sessions',
 'DROP TABLE memberships',
 'DROP TABLE stores',
 'DROP TABLE users',
 'DROP TABLE tenants',
 'DROP INDEX ix_tasks_expired_lease',
 'DROP INDEX ix_tasks_queue',
 'DROP INDEX ix_tasks_scope_created',
 'ALTER TABLE tasks DROP CONSTRAINT "ck_tasks_business_versions"',
 'ALTER TABLE tasks DROP CONSTRAINT "ck_tasks_checkpoint_structure"',
 'ALTER TABLE tasks DROP CONSTRAINT "ck_tasks_input_snapshot_structure"',
 'ALTER TABLE tasks DROP CONSTRAINT "ck_tasks_limits"',
 'ALTER TABLE tasks DROP CONSTRAINT "ck_tasks_manual_user"',
 'ALTER TABLE tasks DROP CONSTRAINT "ck_tasks_result_ref_structure"',
 'ALTER TABLE tasks DROP CONSTRAINT "ck_tasks_row_version"',
 'ALTER TABLE tasks DROP CONSTRAINT "ck_tasks_running_lease"',
 'ALTER TABLE tasks DROP CONSTRAINT "ck_tasks_scope"',
 'ALTER TABLE tasks DROP CONSTRAINT "ck_tasks_status"',
 'ALTER TABLE tasks DROP CONSTRAINT "ck_tasks_task_type"',
 'ALTER TABLE tasks DROP CONSTRAINT "ck_tasks_trigger"',
 'ALTER TABLE tasks DROP CONSTRAINT "uq_tasks_scope_id"',
 'ALTER TABLE tasks DROP CONSTRAINT "uq_tasks_tenant_store_id"',
 'ALTER TABLE tasks DROP COLUMN "row_version"',
 'ALTER TABLE tasks DROP COLUMN "tenant_id"',
 'ALTER TABLE tasks DROP COLUMN "store_id"',
 'ALTER TABLE tasks DROP COLUMN "source_scope_id"',
 'ALTER TABLE tasks DROP COLUMN "task_type"',
 'ALTER TABLE tasks DROP COLUMN "connection_id"',
 'ALTER TABLE tasks DROP COLUMN "binding_version"',
 'ALTER TABLE tasks DROP COLUMN "mode_version"',
 'ALTER TABLE tasks DROP COLUMN "requested_by"',
 'ALTER TABLE tasks DROP COLUMN "trigger"',
 'ALTER TABLE tasks DROP COLUMN "parent_task_id"',
 'ALTER TABLE tasks DROP COLUMN "input_snapshot"',
 'ALTER TABLE tasks DROP COLUMN "checkpoint"',
 'ALTER TABLE tasks DROP COLUMN "rule_version"',
 'ALTER TABLE tasks DROP COLUMN "contract_version"',
 'ALTER TABLE tasks DROP COLUMN "execution_timeout_seconds"',
 'ALTER TABLE tasks DROP COLUMN "deadline_at"',
 'ALTER TABLE tasks DROP COLUMN "not_before"',
 'ALTER TABLE tasks DROP COLUMN "attempt_count"',
 'ALTER TABLE tasks DROP COLUMN "takeover_count"',
 'ALTER TABLE tasks DROP COLUMN "lease_version"',
 'ALTER TABLE tasks DROP COLUMN "last_event_seq"',
 'ALTER TABLE tasks DROP COLUMN "lease_owner"',
 'ALTER TABLE tasks DROP COLUMN "lease_expires_at"',
 'ALTER TABLE tasks DROP COLUMN "heartbeat_at"',
 'ALTER TABLE tasks DROP COLUMN "cancel_requested_at"',
 'ALTER TABLE tasks DROP COLUMN "tool_call_limit"',
 'ALTER TABLE tasks DROP COLUMN "tool_calls_used"',
 'ALTER TABLE tasks DROP COLUMN "result_ref"',
 'ALTER TABLE tasks DROP COLUMN "error_code"',
 'ALTER TABLE tasks DROP COLUMN "error_message"',
 'ALTER TABLE tasks ALTER COLUMN created_at DROP DEFAULT',
 'ALTER TABLE tasks ALTER COLUMN updated_at DROP DEFAULT',
 'ALTER TABLE tasks ALTER COLUMN status DROP DEFAULT')

def upgrade():
    for statement in UPGRADE_SQL:
        op.execute(statement)

def downgrade():
    for statement in DOWNGRADE_SQL:
        op.execute(statement)
