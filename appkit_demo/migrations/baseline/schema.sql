CREATE SEQUENCE assistant_ai_models_id_seq AS integer;
CREATE TABLE assistant_ai_models (
    id integer DEFAULT nextval('assistant_ai_models_id_seq') NOT NULL,
    model_id varchar(100) NOT NULL,
    text varchar(100) NOT NULL,
    icon varchar(50) DEFAULT 'codesandbox' NOT NULL,
    model varchar(100) NOT NULL,
    processor_type varchar(50) NOT NULL,
    stream boolean DEFAULT false NOT NULL,
    temperature float8 DEFAULT '0.05'::float8 NOT NULL,
    supports_tools boolean DEFAULT false NOT NULL,
    supports_attachments boolean DEFAULT false NOT NULL,
    supports_search boolean DEFAULT false NOT NULL,
    supports_skills boolean DEFAULT false NOT NULL,
    active boolean DEFAULT true NOT NULL,
    requires_role varchar,
    api_key text,
    base_url varchar(500),
    on_azure boolean DEFAULT false NOT NULL,
    created_at timestamptz DEFAULT now() NOT NULL,
    enable_tracking boolean DEFAULT true NOT NULL,
    CONSTRAINT assistant_ai_models_model_id_key UNIQUE (model_id),
    CONSTRAINT assistant_ai_models_pkey PRIMARY KEY (id)
);
ALTER SEQUENCE assistant_ai_models_id_seq OWNED BY assistant_ai_models.id;

CREATE TABLE assistant_files (
    id uuid NOT NULL,
    user_id integer NOT NULL,
    thread_id varchar(255) NOT NULL,
    name varchar NOT NULL,
    media_type varchar(100) NOT NULL,
    size integer NOT NULL,
    page_count integer NOT NULL,
    char_count integer NOT NULL,
    pages varchar NOT NULL,
    embedding_model varchar(200),
    sent boolean NOT NULL,
    created_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL,
    CONSTRAINT assistant_files_pkey PRIMARY KEY (id)
);
CREATE INDEX ix_assistant_files_expires_at ON assistant_files (expires_at);
CREATE INDEX ix_assistant_files_owner ON assistant_files (user_id, thread_id);

CREATE TABLE assistant_file_blobs (
    file_id uuid NOT NULL,
    data bytea NOT NULL,
    CONSTRAINT assistant_file_blobs_pkey PRIMARY KEY (file_id),
    CONSTRAINT assistant_file_blobs_file_id_fkey FOREIGN KEY (file_id) REFERENCES assistant_files(id) ON DELETE CASCADE
);

CREATE SEQUENCE assistant_file_chunks_id_seq AS integer;
CREATE TABLE assistant_file_chunks (
    id integer DEFAULT nextval('assistant_file_chunks_id_seq') NOT NULL,
    file_id uuid NOT NULL,
    page integer NOT NULL,
    title varchar NOT NULL,
    text varchar NOT NULL,
    tsv tsvector,
    embedding vector,
    CONSTRAINT assistant_file_chunks_pkey PRIMARY KEY (id),
    CONSTRAINT assistant_file_chunks_file_id_fkey FOREIGN KEY (file_id) REFERENCES assistant_files(id) ON DELETE CASCADE
);
ALTER SEQUENCE assistant_file_chunks_id_seq OWNED BY assistant_file_chunks.id;
CREATE INDEX ix_assistant_file_chunks_file_id ON assistant_file_chunks (file_id);

CREATE SEQUENCE mcp_server_id_seq AS integer;
CREATE TABLE assistant_mcp_servers (
    id integer DEFAULT nextval('mcp_server_id_seq') NOT NULL,
    name varchar(100) NOT NULL,
    url varchar NOT NULL,
    description varchar,
    headers varchar NOT NULL,
    prompt varchar(2000),
    auth_type varchar(32) NOT NULL,
    discovery_url varchar(512),
    oauth_issuer varchar(512),
    oauth_authorize_url varchar(512),
    oauth_token_url varchar(512),
    oauth_scopes varchar(1000),
    oauth_discovered_at timestamptz,
    oauth_client_id varchar,
    oauth_client_secret varchar,
    active boolean DEFAULT true NOT NULL,
    required_role varchar,
    inject_user_id boolean DEFAULT false NOT NULL,
    CONSTRAINT mcp_server_name_key UNIQUE (name),
    CONSTRAINT mcp_server_pkey PRIMARY KEY (id)
);
ALTER SEQUENCE mcp_server_id_seq OWNED BY assistant_mcp_servers.id;
CREATE INDEX ix_mcp_server_id ON assistant_mcp_servers (id);

CREATE SEQUENCE assistant_mcp_user_token_id_seq AS integer;
CREATE TABLE assistant_mcp_user_token (
    id integer DEFAULT nextval('assistant_mcp_user_token_id_seq') NOT NULL,
    user_id integer NOT NULL,
    mcp_server_id integer NOT NULL,
    access_token varchar NOT NULL,
    refresh_token varchar,
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    CONSTRAINT assistant_mcp_user_token_pkey PRIMARY KEY (id),
    CONSTRAINT assistant_mcp_user_token_mcp_server_id_fkey FOREIGN KEY (mcp_server_id) REFERENCES assistant_mcp_servers(id) ON DELETE CASCADE
);
ALTER SEQUENCE assistant_mcp_user_token_id_seq OWNED BY assistant_mcp_user_token.id;
CREATE INDEX ix_assistant_mcp_user_token_mcp_server_id ON assistant_mcp_user_token (mcp_server_id);
CREATE INDEX ix_assistant_mcp_user_token_user_id ON assistant_mcp_user_token (user_id);
CREATE UNIQUE INDEX ix_assistant_mcp_user_token_user_server ON assistant_mcp_user_token (user_id, mcp_server_id);

CREATE SEQUENCE assistant_skills_id_seq AS integer;
CREATE TABLE assistant_skills (
    id integer DEFAULT nextval('assistant_skills_id_seq') NOT NULL,
    openai_id varchar(255) NOT NULL,
    name varchar(100) NOT NULL,
    description varchar(5000),
    default_version varchar(20) DEFAULT '1' NOT NULL,
    latest_version varchar(20) DEFAULT '1' NOT NULL,
    active boolean DEFAULT true NOT NULL,
    required_role varchar,
    last_synced timestamptz DEFAULT now() NOT NULL,
    api_key_hash varchar(64),
    provider varchar(20) DEFAULT 'openai' NOT NULL,
    bundle bytea,
    bundle_sha256 varchar(64),
    model_ids varchar[],
    CONSTRAINT assistant_skills_openai_id_key UNIQUE (openai_id),
    CONSTRAINT assistant_skills_pkey PRIMARY KEY (id)
);
ALTER SEQUENCE assistant_skills_id_seq OWNED BY assistant_skills.id;
CREATE INDEX ix_assistant_skills_api_key_hash ON assistant_skills (api_key_hash);

CREATE SEQUENCE system_prompt_id_seq AS integer;
CREATE TABLE assistant_system_prompt (
    id integer DEFAULT nextval('system_prompt_id_seq') NOT NULL,
    name varchar(200) NOT NULL,
    prompt varchar(20000) NOT NULL,
    version integer NOT NULL,
    user_id integer NOT NULL,
    created_at timestamptz NOT NULL,
    CONSTRAINT system_prompt_pkey PRIMARY KEY (id)
);
ALTER SEQUENCE system_prompt_id_seq OWNED BY assistant_system_prompt.id;

CREATE SEQUENCE assistant_thread_id_seq AS integer;
CREATE TABLE assistant_thread (
    id integer DEFAULT nextval('assistant_thread_id_seq') NOT NULL,
    thread_id varchar NOT NULL,
    user_id integer NOT NULL,
    title varchar NOT NULL,
    state varchar NOT NULL,
    ai_model varchar NOT NULL,
    active boolean NOT NULL,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    messages varchar NOT NULL,
    vector_store_id varchar(255),
    mcp_server_ids integer[] DEFAULT '{}'::integer[] NOT NULL,
    skill_openai_ids varchar[] DEFAULT '{}'::varchar[] NOT NULL,
    CONSTRAINT assistant_thread_pkey PRIMARY KEY (id)
);
ALTER SEQUENCE assistant_thread_id_seq OWNED BY assistant_thread.id;
CREATE UNIQUE INDEX ix_assistant_thread_thread_id ON assistant_thread (thread_id);
CREATE INDEX ix_assistant_thread_user_id ON assistant_thread (user_id);

CREATE SEQUENCE assistant_file_uploads_id_seq AS integer;
CREATE TABLE assistant_file_uploads (
    id integer DEFAULT nextval('assistant_file_uploads_id_seq') NOT NULL,
    filename varchar(255) NOT NULL,
    openai_file_id varchar(255) NOT NULL,
    vector_store_id varchar(255) NOT NULL,
    thread_id integer NOT NULL,
    user_id integer NOT NULL,
    file_size integer DEFAULT 0 NOT NULL,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    vector_store_name varchar(255) DEFAULT '' NOT NULL,
    ai_model varchar(100) DEFAULT '' NOT NULL,
    CONSTRAINT assistant_file_uploads_pkey PRIMARY KEY (id),
    CONSTRAINT assistant_file_uploads_thread_id_fkey FOREIGN KEY (thread_id) REFERENCES assistant_thread(id) ON DELETE CASCADE
);
ALTER SEQUENCE assistant_file_uploads_id_seq OWNED BY assistant_file_uploads.id;
CREATE INDEX ix_assistant_file_uploads_ai_model ON assistant_file_uploads (ai_model);
CREATE INDEX ix_assistant_file_uploads_openai_file_id ON assistant_file_uploads (openai_file_id);
CREATE INDEX ix_assistant_file_uploads_thread_id ON assistant_file_uploads (thread_id);
CREATE INDEX ix_assistant_file_uploads_user_id ON assistant_file_uploads (user_id);
CREATE INDEX ix_assistant_file_uploads_vector_store_id ON assistant_file_uploads (vector_store_id);

CREATE SEQUENCE assistant_user_prompts_id_seq AS integer;
CREATE TABLE assistant_user_prompts (
    id integer DEFAULT nextval('assistant_user_prompts_id_seq') NOT NULL,
    user_id integer NOT NULL,
    handle varchar(50) NOT NULL,
    description varchar(2000) DEFAULT '' NOT NULL,
    prompt_text varchar(20000) NOT NULL,
    version integer NOT NULL,
    is_latest boolean DEFAULT false NOT NULL,
    is_shared boolean DEFAULT false NOT NULL,
    created_at timestamptz DEFAULT CURRENT_TIMESTAMP NOT NULL,
    mcp_server_ids integer[] DEFAULT '{}'::integer[] NOT NULL,
    skill_ids integer[] DEFAULT '{}'::integer[] NOT NULL,
    CONSTRAINT assistant_user_prompts_pkey PRIMARY KEY (id)
);
ALTER SEQUENCE assistant_user_prompts_id_seq OWNED BY assistant_user_prompts.id;
CREATE INDEX ix_assistant_user_prompts_user_id ON assistant_user_prompts (user_id);
CREATE INDEX ix_user_prompt_listing ON assistant_user_prompts (user_id, is_latest);
CREATE INDEX ix_user_prompt_lookup ON assistant_user_prompts (user_id, handle);
CREATE INDEX ix_user_prompt_shared ON assistant_user_prompts (is_shared, is_latest);

CREATE SEQUENCE assistant_user_skill_selections_id_seq AS integer;
CREATE TABLE assistant_user_skill_selections (
    id integer DEFAULT nextval('assistant_user_skill_selections_id_seq') NOT NULL,
    user_id integer NOT NULL,
    skill_openai_id varchar(255) NOT NULL,
    enabled boolean DEFAULT false NOT NULL,
    CONSTRAINT assistant_user_skill_selections_pkey PRIMARY KEY (id)
);
ALTER SEQUENCE assistant_user_skill_selections_id_seq OWNED BY assistant_user_skill_selections.id;
CREATE INDEX ix_assistant_user_skill_selections_skill_openai_id ON assistant_user_skill_selections (skill_openai_id);
CREATE INDEX ix_assistant_user_skill_selections_user_id ON assistant_user_skill_selections (user_id);
CREATE UNIQUE INDEX ix_user_skill_unique ON assistant_user_skill_selections (user_id, skill_openai_id);

CREATE TABLE copilotkit_conversation_entries (
    id varchar(64) NOT NULL,
    parent_id varchar(64),
    kind varchar(32) NOT NULL,
    message varchar NOT NULL,
    created timestamptz DEFAULT now() NOT NULL,
    CONSTRAINT copilotkit_conversation_entries_pkey PRIMARY KEY (id),
    CONSTRAINT copilotkit_conversation_entries_parent_id_fkey FOREIGN KEY (parent_id) REFERENCES copilotkit_conversation_entries(id)
);
CREATE INDEX ix_copilotkit_conversation_entries_parent_id ON copilotkit_conversation_entries (parent_id);

CREATE TABLE copilotkit_conversations (
    conversation_id varchar(255) NOT NULL,
    head_id varchar(64),
    scope varchar(255),
    revision varchar(64) NOT NULL,
    usage json NOT NULL,
    deferred_tool_requests varchar,
    forked_from varchar(255),
    forked_at varchar(64),
    title varchar,
    metadata varchar,
    branches json NOT NULL,
    updated_at timestamptz NOT NULL,
    format_version integer NOT NULL,
    CONSTRAINT copilotkit_conversations_pkey PRIMARY KEY (conversation_id),
    CONSTRAINT copilotkit_conversations_head_id_fkey FOREIGN KEY (head_id) REFERENCES copilotkit_conversation_entries(id)
);
CREATE INDEX ix_copilotkit_conversations_scope_updated ON copilotkit_conversations (scope, updated_at);

CREATE SEQUENCE imagecreator_generated_images_id_seq AS integer;
CREATE TABLE imagecreator_generated_images (
    id integer DEFAULT nextval('imagecreator_generated_images_id_seq') NOT NULL,
    user_id integer NOT NULL,
    prompt varchar(4000) NOT NULL,
    style varchar(100),
    model varchar(100) NOT NULL,
    image_data bytea NOT NULL,
    content_type varchar(50) NOT NULL,
    width integer NOT NULL,
    height integer NOT NULL,
    quality varchar(20),
    config json,
    created_at timestamptz DEFAULT now() NOT NULL,
    enhanced_prompt varchar(8000),
    is_uploaded boolean DEFAULT false NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    CONSTRAINT imagecreator_generated_images_pkey PRIMARY KEY (id)
);
ALTER SEQUENCE imagecreator_generated_images_id_seq OWNED BY imagecreator_generated_images.id;
CREATE INDEX ix_imagecreator_generated_images_created_at ON imagecreator_generated_images (created_at);
CREATE INDEX ix_imagecreator_generated_images_is_deleted ON imagecreator_generated_images (is_deleted);
CREATE INDEX ix_imagecreator_generated_images_is_uploaded ON imagecreator_generated_images (is_uploaded);
CREATE INDEX ix_imagecreator_generated_images_user_id ON imagecreator_generated_images (user_id);

CREATE SEQUENCE imagecreator_generator_models_id_seq AS integer;
CREATE TABLE imagecreator_generator_models (
    id integer DEFAULT nextval('imagecreator_generator_models_id_seq') NOT NULL,
    model_id varchar(100) NOT NULL,
    model varchar(100) NOT NULL,
    label varchar(100) NOT NULL,
    processor_type varchar(255) NOT NULL,
    api_key varchar NOT NULL,
    base_url varchar,
    extra_config json,
    required_role varchar,
    active boolean DEFAULT true NOT NULL,
    created_at timestamptz DEFAULT now() NOT NULL,
    CONSTRAINT imagecreator_generator_models_model_id_key UNIQUE (model_id),
    CONSTRAINT imagecreator_generator_models_pkey PRIMARY KEY (id)
);
ALTER SEQUENCE imagecreator_generator_models_id_seq OWNED BY imagecreator_generator_models.id;
CREATE INDEX ix_imagecreator_generator_models_active ON imagecreator_generator_models (active);
