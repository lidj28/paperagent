"""SQLite fixtures for existing profiles, shared by browser and API tests."""

import json
from uuid import uuid4


def seed_profile(db, values):
    """Populate an existing user profile in an isolated test library."""
    profile_id = uuid4().hex
    with db._connect() as conn:
        conn.execute(
            """INSERT INTO agent_profiles
               (id, name, complexity_level, model_config_json, mcp_server_ids_json,
                knowledge_base_ids_json, pipeline_params_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)""",
            (profile_id, values.get("name", "Test"), values.get("complexity_level", "standard"),
             json.dumps(values.get("model_config", {})), json.dumps(values.get("mcp_server_ids", [])),
             json.dumps(values.get("knowledge_base_ids", [])), json.dumps(values.get("pipeline_params", {}))),
        )
    return db.get_agent_profile(profile_id)
