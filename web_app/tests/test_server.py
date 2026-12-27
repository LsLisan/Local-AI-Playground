import io
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch
import zipfile

from web_app import server
from web_app.core import config, ollama
from web_app.features.agents import service as agent_service
from web_app.features.api_keys import service as api_key_service
from web_app.features.attachments import service as attachment_service
from web_app.features.chat import service as chat_service
from web_app.features.metrics import service as metrics_service
from web_app.features.models import service as model_service


class OllamaStreamingTests(unittest.TestCase):
    def test_stream_request_posts_streaming_chat_and_reads_ndjson(self) -> None:
        response = MagicMock()
        response.__enter__.return_value = response
        response.__iter__.return_value = iter(
            [
                b'{"message":{"content":"Hello"}}\n',
                b'{"done":true,"model":"test-model"}\n',
            ]
        )
        payload = {"model": "test-model", "stream": True, "messages": []}
        with patch.object(ollama, "urlopen", return_value=response) as urlopen:
            chunks = list(ollama.stream_request("/api/chat", payload))

        request = urlopen.call_args.args[0]
        self.assertEqual(json.loads(request.data), payload)
        self.assertEqual(
            chunks,
            [
                {"message": {"content": "Hello"}},
                {"done": True, "model": "test-model"},
            ],
        )


class AgentStorageTests(unittest.TestCase):
    def test_missing_profiles_create_a_separate_default_agent_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (
                patch.object(config, "AGENTS_DIR", root / "agents"),
                patch.object(config, "LEGACY_AGENTS_FILE", root / "agents.json"),
                patch.object(config, "LEGACY_SKILLS_DIR", root / "legacy-skills"),
            ):
                agents = agent_service.load_agents()
                profile_path = agent_service.agent_profile_path("general")
                profile_exists = profile_path.is_file()
                skills_directory_exists = agent_service.agent_skills_directory("general").is_dir()

        self.assertEqual(agents[0]["id"], "general")
        self.assertEqual(agents[0]["skill_paths"], [])
        self.assertTrue(profile_exists)
        self.assertTrue(skills_directory_exists)

    def test_agents_are_stored_in_separate_profile_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            agents_dir = Path(directory) / "agents"
            agents = [
                {"id": "writer", "name": "Writer", "instructions": "Write.", "skill_paths": []},
                {"id": "reviewer", "name": "Reviewer", "instructions": "Review.", "skill_paths": []},
            ]
            with patch.object(config, "AGENTS_DIR", agents_dir):
                for agent in agents:
                    agent_service.save_agent_profile(agent)
                loaded_agents = agent_service.load_agents()
                profile_paths = [
                    agent_service.agent_profile_path(agent["id"]) for agent in agents
                ]
                profiles_exist = all(path.is_file() for path in profile_paths)

        self.assertEqual({agent["id"] for agent in loaded_agents}, {"writer", "reviewer"})
        self.assertEqual(len(set(profile_paths)), 2)
        self.assertTrue(profiles_exist)

    def test_legacy_agents_and_skills_are_migrated_without_deleting_source(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            legacy_agents_file = root / "agents.json"
            legacy_skills_dir = root / "legacy-skills"
            legacy_skills_dir.joinpath("writing", "SKILL.md").parent.mkdir(parents=True)
            legacy_skills_dir.joinpath("writing", "SKILL.md").write_text(
                "Prefer concise prose.", encoding="utf-8"
            )
            legacy_agents_file.write_text(
                json.dumps(
                    [
                        {
                            "id": "writer",
                            "name": "Writer",
                            "instructions": "Write.",
                            "skill_paths": ["writing/SKILL.md"],
                        },
                        {
                            "id": "reviewer",
                            "name": "Reviewer",
                            "instructions": "Review.",
                            "skill_paths": [],
                        },
                    ]
                ),
                encoding="utf-8",
            )
            with (
                patch.object(config, "AGENTS_DIR", root / "agents"),
                patch.object(config, "LEGACY_AGENTS_FILE", legacy_agents_file),
                patch.object(config, "LEGACY_SKILLS_DIR", legacy_skills_dir),
            ):
                agents = agent_service.load_agents()
                writer_skill = agent_service.resolve_skill_path("writer", "writing/SKILL.md")
                reviewer_skill = agent_service.resolve_skill_path(
                    "reviewer", "writing/SKILL.md"
                )
                writer_content = writer_skill.read_text(encoding="utf-8")
                copied_content = reviewer_skill.read_bytes()
                original_content = (
                    legacy_skills_dir.joinpath("writing", "SKILL.md").read_bytes()
                )
                legacy_file_exists = legacy_agents_file.is_file()

        self.assertEqual({agent["id"] for agent in agents}, {"writer", "reviewer"})
        self.assertIn("Prefer concise prose.", writer_content)
        self.assertEqual(copied_content, original_content)
        self.assertTrue(legacy_file_exists)

    def test_saving_agents_creates_one_profile_file_per_agent(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            handler = object.__new__(server.StudioHandler)
            handler._read_json = Mock(
                side_effect=[
                    {"name": "Writer", "instructions": "Write.", "skill_paths": []},
                    {"name": "Reviewer", "instructions": "Review.", "skill_paths": []},
                ]
            )
            handler._send_json = Mock()
            with (
                patch.object(config, "AGENTS_DIR", root / "agents"),
                patch.object(config, "LEGACY_AGENTS_FILE", root / "agents.json"),
                patch.object(config, "LEGACY_SKILLS_DIR", root / "legacy-skills"),
            ):
                handler._save_agent()
                handler._save_agent()
                agents = agent_service.load_agents()
                profile_paths = [
                    agent_service.agent_profile_path(agent["id"]) for agent in agents
                ]
                profiles_exist = all(path.is_file() for path in profile_paths)

        self.assertEqual({agent["name"] for agent in agents}, {"General Assistant", "Writer", "Reviewer"})
        self.assertEqual(len(profile_paths), 3)
        self.assertTrue(profiles_exist)


class LocalApiKeyTests(unittest.TestCase):
    def test_api_key_is_saved_as_a_hash_and_can_be_revoked(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            key_file = Path(directory) / "api_key.json"
            with patch.object(config, "API_KEY_FILE", key_file):
                old_key = api_key_service.generate()
                key = api_key_service.generate()
                saved_data = json.loads(key_file.read_text(encoding="utf-8"))
                old_key_is_valid = api_key_service.matches(old_key)
                key_is_valid = api_key_service.matches(key)
                wrong_key_is_valid = api_key_service.matches("las_not-the-key")
                api_key_service.revoke()
                file_exists_after_revoke = key_file.exists()

        self.assertTrue(key.startswith("las_"))
        self.assertEqual(
            saved_data,
            {"key_hash": hashlib.sha256(key.encode("utf-8")).hexdigest()},
        )
        self.assertNotIn(key, json.dumps(saved_data))
        self.assertFalse(old_key_is_valid)
        self.assertTrue(key_is_valid)
        self.assertFalse(wrong_key_is_valid)
        self.assertFalse(file_exists_after_revoke)

    def test_untrusted_origin_cannot_generate_an_api_key(self) -> None:
        handler = object.__new__(server.StudioHandler)
        handler.headers = {"Origin": "http://attacker.example"}
        handler.server = SimpleNamespace(server_address=("127.0.0.1", 7860))
        handler._send_json = Mock()
        with patch.object(api_key_service, "generate") as generate_key:
            handler._generate_api_key()

        generate_key.assert_not_called()
        handler._send_json.assert_called_once_with(
            403, {"error": "API key settings are only available locally."}
        )

    def test_chat_api_requires_a_valid_bearer_key(self) -> None:
        handler = object.__new__(server.StudioHandler)
        handler.headers = {"Authorization": "Bearer example-key"}
        handler._send_json = Mock()
        handler._chat = Mock()
        with patch.object(api_key_service, "matches", return_value=False):
            handler._authenticated_chat()

        handler._chat.assert_not_called()
        handler._send_json.assert_called_once_with(
            401,
            {"error": "A valid API key is required. Generate one in Settings."},
        )

    def test_authenticated_chat_passes_through_to_local_chat(self) -> None:
        handler = object.__new__(server.StudioHandler)
        handler.headers = {"Authorization": "Bearer example-key"}
        handler._chat = Mock()
        with patch.object(api_key_service, "matches", return_value=True):
            handler._authenticated_chat()

        handler._chat.assert_called_once_with()


class SkillTests(unittest.TestCase):
    def test_skill_path_cannot_escape_skill_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "agents"
            with patch.object(config, "AGENTS_DIR", root):
                with self.assertRaisesRegex(ValueError, "stay inside"):
                    agent_service.resolve_skill_path("writer", "../outside.md")

    def test_system_prompt_includes_current_skill_contents(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "agents"
            skill_file = root / "writer" / "skills" / "writing" / "SKILL.md"
            skill_file.parent.mkdir(parents=True)
            skill_file.write_text("Prefer concrete, direct language.", encoding="utf-8")
            agent = {
                "id": "writer",
                "instructions": "You help edit writing.",
                "skill_paths": ["writing/SKILL.md"],
            }
            with patch.object(config, "AGENTS_DIR", root):
                prompt = agent_service.build_system_prompt(agent)

        self.assertIn("You help edit writing.", prompt)
        self.assertIn("## Skill: writing", prompt)
        self.assertIn("Prefer concrete, direct language.", prompt)

    def test_skill_discovery_is_limited_to_the_selected_agent(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "agents"
            example = root / "writer" / "skills" / "writing" / "SKILL.md"
            example.parent.mkdir(parents=True)
            example.write_text("Write clearly.", encoding="utf-8")
            (root / "writer" / "skills" / "README.md").write_text(
                "How to add skills.", encoding="utf-8"
            )
            other_skill = root / "reviewer" / "skills" / "review.md"
            other_skill.parent.mkdir(parents=True)
            other_skill.write_text("Review clearly.", encoding="utf-8")
            with patch.object(config, "AGENTS_DIR", root):
                skills = agent_service.list_skills("writer")

        self.assertEqual(skills, [{"path": "writing/SKILL.md", "name": "writing"}])

    def test_an_agent_cannot_load_another_agents_skill(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "agents"
            for agent_id, instruction in (("writer", "Writing only."), ("reviewer", "Review only.")):
                skill_file = root / agent_id / "skills" / "shared-name.md"
                skill_file.parent.mkdir(parents=True)
                skill_file.write_text(instruction, encoding="utf-8")

            with patch.object(config, "AGENTS_DIR", root):
                writer_prompt = agent_service.build_system_prompt(
                    {"id": "writer", "instructions": "Writer", "skill_paths": ["shared-name.md"]}
                )
                reviewer_prompt = agent_service.build_system_prompt(
                    {"id": "reviewer", "instructions": "Reviewer", "skill_paths": ["shared-name.md"]}
                )

        self.assertIn("Writing only.", writer_prompt)
        self.assertNotIn("Review only.", writer_prompt)
        self.assertIn("Review only.", reviewer_prompt)
        self.assertNotIn("Writing only.", reviewer_prompt)

    def test_skills_api_requires_a_known_agent_id(self) -> None:
        handler = object.__new__(server.StudioHandler)
        handler.path = "/api/skills?agent_id=writer"
        handler._send_json = Mock()
        handler._handle_api = lambda action: action()
        expected = [{"path": "writing/SKILL.md", "name": "writing"}]
        with (
            patch.object(
            agent_service,
                "load_agents",
                return_value=[
                    {"id": "writer", "name": "Writer", "instructions": "", "skill_paths": []}
                ],
            ),
        patch.object(agent_service, "list_skills", return_value=expected) as list_skills,
        ):
            handler.do_GET()

        list_skills.assert_called_once_with("writer")
        handler._send_json.assert_called_once_with(200, expected)


class FileInputTests(unittest.TestCase):
    def test_chat_message_preserves_validated_image_data(self) -> None:
        image_data = "AQID"
        messages = chat_service.validate_messages(
            [{"role": "user", "content": "Describe this.", "images": [image_data]}]
        )

        self.assertEqual(messages[0]["images"], [image_data])

    def test_invalid_image_data_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "base64"):
            chat_service.validate_messages(
                [{"role": "user", "content": "Describe this.", "images": ["not-base64!"]}]
            )

    def test_docx_text_is_extracted(self) -> None:
        document = io.BytesIO()
        xml = (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>Local document text</w:t></w:r></w:p></w:body></w:document>"
        )
        with zipfile.ZipFile(document, "w") as archive:
            archive.writestr("word/document.xml", xml)

        text = attachment_service.extract_document_text("notes.docx", document.getvalue())

        self.assertEqual(text, "Local document text")

    def test_pdf_is_parsed_and_empty_scans_are_reported(self) -> None:
        from pypdf import PdfWriter

        document = io.BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=100)
        writer.write(document)

        with self.assertRaisesRegex(ValueError, "No readable text"):
            attachment_service.extract_document_text("blank.pdf", document.getvalue())

    def test_audio_transcription_uses_ollamas_multipart_endpoint(self) -> None:
        response = MagicMock()
        response.read.return_value = b"Recognized words."
        response.__enter__.return_value = response
        with patch.object(attachment_service, "urlopen", return_value=response) as urlopen:
            transcript = attachment_service.transcribe_wav(
                "audio-model", "voice.wav", b"wav-data"
            )

        request = urlopen.call_args.args[0]
        self.assertEqual(transcript, "Recognized words.")
        self.assertTrue(request.full_url.endswith("/v1/audio/transcriptions"))
        self.assertIn(b'name="model"', request.data)
        self.assertIn(b"audio-model", request.data)
        self.assertIn(b"wav-data", request.data)

    def test_audio_transcription_rejects_models_without_audio_support(self) -> None:
        handler = object.__new__(server.StudioHandler)
        handler._read_json = Mock(
            return_value={
                "model": "vision-model",
                "filename": "voice.wav",
                "audio_base64": "d2F2",
            }
        )
        handler._send_json = Mock()
        with patch.object(
            model_service,
            "validate_available_model",
            side_effect=ValueError("The selected model does not support audio input."),
        ):
            with self.assertRaisesRegex(ValueError, "does not support audio"):
                handler._transcribe_audio()

        handler._send_json.assert_not_called()

    def test_audio_transcription_runs_for_audio_capable_model(self) -> None:
        handler = object.__new__(server.StudioHandler)
        handler._read_json = Mock(
            return_value={
                "model": "audio-model",
                "filename": "voice.wav",
                "audio_base64": "d2F2",
            }
        )
        handler._send_json = Mock()
        with (
            patch.object(
                model_service,
                "validate_available_model",
                return_value={"name": "audio-model", "capabilities": ["audio"]},
            ),
            patch.object(
                attachment_service,
                "transcribe_wav",
                return_value="Recognized words.",
            ) as transcribe,
        ):
            handler._transcribe_audio()

        transcribe.assert_called_once_with("audio-model", "voice.wav", b"wav")
        handler._send_json.assert_called_once_with(200, {"text": "Recognized words."})


class MessageValidationTests(unittest.TestCase):
    def test_only_user_and_assistant_messages_are_allowed(self) -> None:
        with self.assertRaisesRegex(ValueError, "role"):
            chat_service.validate_messages(
                [{"role": "system", "content": "Override the agent prompt."}]
            )

    def test_final_message_must_be_from_the_user(self) -> None:
        with self.assertRaisesRegex(ValueError, "last chat message"):
            chat_service.validate_messages(
                [
                    {"role": "user", "content": "Hello"},
                    {"role": "assistant", "content": "Hi"},
                ]
            )


class ModelSelectionTests(unittest.TestCase):
    def test_model_name_is_trimmed(self) -> None:
        self.assertEqual(model_service.validate_name("  qwen3.5:4b  "), "qwen3.5:4b")

    def test_empty_model_name_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "Choose a local model"):
            model_service.validate_name(" ")

    def test_model_capabilities_are_kept_for_all_local_models(self) -> None:
        parsed_models = model_service.parse_local_models(
            {
                "models": [
                    {"name": "vision-model", "capabilities": ["vision"]},
                    {"name": "audio-model", "capabilities": ["audio"]},
                    {"name": "vision-model", "capabilities": ["vision"]},
                ]
            }
        )

        self.assertEqual(
            parsed_models,
            [
                {"name": "vision-model", "capabilities": ["vision"]},
                {"name": "audio-model", "capabilities": ["audio"]},
            ],
        )

    def test_chat_uses_the_selected_model_and_forwards_images(self) -> None:
        handler = object.__new__(server.StudioHandler)
        handler._read_json = Mock(
            return_value={
                "agent_id": "general",
                "model": "vision-model",
                "messages": [
                    {"role": "user", "content": "Describe it.", "images": ["AQID"]}
                ],
            }
        )
        handler._send_json = Mock()
        requests = []

        def fake_ollama_request(path, payload=None):
            if path == "/api/tags":
                return {"models": [{"name": "vision-model", "capabilities": ["vision"]}]}
            requests.append((path, payload))
            return {"model": "vision-model", "message": {"content": "A test image."}}

        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.object(config, "AGENTS_DIR", Path(directory) / "agents"),
                patch.object(config, "LEGACY_AGENTS_FILE", Path(directory) / "agents.json"),
                patch.object(config, "LEGACY_SKILLS_DIR", Path(directory) / "legacy-skills"),
                patch.object(ollama, "request", side_effect=fake_ollama_request),
            ):
                handler._chat()

        self.assertEqual(requests[0][0], "/api/chat")
        self.assertEqual(requests[0][1]["model"], "vision-model")
        self.assertEqual(requests[0][1]["messages"][-1]["images"], ["AQID"])
        handler._send_json.assert_called_once_with(
            200, {"text": "A test image.", "model": "vision-model"}
        )

    def test_browser_chat_stream_sends_text_and_completion_events(self) -> None:
        handler = object.__new__(server.StudioHandler)
        handler._read_json = Mock(
            return_value={
                "agent_id": "general",
                "model": "test-model",
                "messages": [{"role": "user", "content": "Hello"}],
            }
        )
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        handler.wfile = Mock()
        handler._send_stream_event = Mock()
        handler.close_connection = False
        chunks = iter(
            [
                {"message": {"content": "Hello"}},
                {"done": True, "model": "test-model"},
            ]
        )
        with patch.object(chat_service, "generate_response_stream", return_value=chunks):
            handler._stream_chat()

        handler.send_response.assert_called_once_with(200)
        self.assertEqual(
            handler._send_stream_event.call_args_list,
            [
                unittest.mock.call({"text": "Hello"}),
                unittest.mock.call({"done": True, "model": "test-model"}),
            ],
        )
        self.assertTrue(handler.close_connection)


class ModelLifecycleTests(unittest.TestCase):
    def test_running_models_lists_loaded_model_names(self) -> None:
        with patch.object(
            ollama,
            "request",
            return_value={
                "models": [{"name": "qwen3.5:4b"}, {"model": "other", "name": "other"}]
            },
        ):
            running = model_service.running_models()

        self.assertEqual(running, ["qwen3.5:4b", "other"])

    def test_start_model_keeps_the_selected_model_loaded(self) -> None:
        with (
            patch.object(
                model_service,
                "validate_available_model",
                return_value={"name": "qwen3.5:4b"},
            ),
            patch.object(ollama, "request", return_value={}) as request,
        ):
            model_service.start_model("qwen3.5:4b")

        request.assert_called_once_with(
            "/api/generate",
            {"model": "qwen3.5:4b", "stream": False, "keep_alive": -1},
        )

    def test_stop_model_unloads_the_selected_model(self) -> None:
        with (
            patch.object(
                model_service,
                "validate_available_model",
                return_value={"name": "qwen3.5:4b"},
            ),
            patch.object(ollama, "request", return_value={}) as request,
        ):
            model_service.stop_model("qwen3.5:4b")

        request.assert_called_once_with(
            "/api/generate",
            {"model": "qwen3.5:4b", "stream": False, "keep_alive": 0},
        )

    def test_post_route_starts_selected_model(self) -> None:
        handler = object.__new__(server.StudioHandler)
        handler.path = "/api/models/start"
        handler._read_json = Mock(return_value={"model": "qwen3.5:4b"})
        handler._send_json = Mock()
        handler._handle_api = lambda action: action()
        with patch.object(model_service, "start_model") as start_model:
            handler.do_POST()

        start_model.assert_called_once_with("qwen3.5:4b")
        handler._send_json.assert_called_once_with(
            200, {"model": "qwen3.5:4b", "running": True}
        )

    def test_post_route_stops_selected_model(self) -> None:
        handler = object.__new__(server.StudioHandler)
        handler.path = "/api/models/stop"
        handler._read_json = Mock(return_value={"model": "qwen3.5:4b"})
        handler._send_json = Mock()
        handler._handle_api = lambda action: action()
        with patch.object(model_service, "stop_model") as stop_model:
            handler.do_POST()

        stop_model.assert_called_once_with("qwen3.5:4b")
        handler._send_json.assert_called_once_with(
            200, {"model": "qwen3.5:4b", "running": False}
        )

    def test_model_status_route_lists_running_models(self) -> None:
        handler = object.__new__(server.StudioHandler)
        handler.path = "/api/models/status"
        handler._send_json = Mock()
        handler._handle_api = lambda action: action()
        with patch.object(model_service, "running_models", return_value=["model-a"]):
            handler.do_GET()

        handler._send_json.assert_called_once_with(
            200, {"running_models": ["model-a"]}
        )


class SystemMetricsTests(unittest.TestCase):
    def test_nvidia_metrics_parse_usage_and_vram(self) -> None:
        metrics = metrics_service.parse_nvidia_smi_output(
            "NVIDIA GeForce RTX 5060, 37, 2048, 8192\n"
        )

        self.assertTrue(metrics["available"])
        self.assertEqual(metrics["name"], "NVIDIA GeForce RTX 5060")
        self.assertEqual(metrics["utilization_percent"], 37)
        self.assertEqual(metrics["memory_used_bytes"], 2048 * 1024 * 1024)
        self.assertEqual(metrics["memory_total_bytes"], 8192 * 1024 * 1024)

    def test_system_metrics_include_cpu_ram_and_optional_gpu(self) -> None:
        memory = Mock(percent=54.0, used=8_000, total=16_000)
        gpu_output = "NVIDIA GeForce RTX 5060, 37, 2048, 8192\n"
        with (
            patch.object(metrics_service.psutil, "cpu_percent", return_value=12.5),
            patch.object(metrics_service.psutil, "virtual_memory", return_value=memory),
            patch.object(
                metrics_service.subprocess,
                "run",
                return_value=Mock(returncode=0, stdout=gpu_output, stderr=""),
            ),
        ):
            metrics = metrics_service.read_system_metrics()

        self.assertEqual(metrics["cpu_percent"], 12.5)
        self.assertEqual(metrics["memory"], {"percent": 54.0, "used_bytes": 8_000, "total_bytes": 16_000})
        self.assertEqual(metrics["gpu"]["name"], "NVIDIA GeForce RTX 5060")

    def test_missing_nvidia_smi_reports_gpu_metrics_unavailable(self) -> None:
        with patch.object(metrics_service.subprocess, "run", side_effect=FileNotFoundError):
            metrics = metrics_service.read_gpu_metrics()

        self.assertFalse(metrics["available"])
        self.assertIn("nvidia-smi is not installed", metrics["detail"])

    def test_metrics_api_route_returns_local_usage(self) -> None:
        handler = object.__new__(server.StudioHandler)
        handler.path = "/api/metrics"
        handler._send_json = Mock()
        handler._handle_api = lambda action: action()
        expected = {"cpu_percent": 20.0, "memory": {}, "gpu": {}}
        with patch.object(metrics_service, "read_system_metrics", return_value=expected):
            handler.do_GET()

        handler._send_json.assert_called_once_with(200, expected)


class StaticAssetTests(unittest.TestCase):
    def test_feature_modules_are_served_as_javascript(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            static_root = Path(directory) / "static"
            feature_file = static_root / "features" / "example.js"
            feature_file.parent.mkdir(parents=True)
            feature_file.write_text("export const ready = true;", encoding="utf-8")
            handler = object.__new__(server.StudioHandler)
            handler._send_file = Mock()
            handler._send_json = Mock()
            with patch.object(config, "STATIC_DIR", static_root):
                handler._send_static_asset("/static/features/example.js")

        handler._send_file.assert_called_once_with(
            feature_file.resolve(), "text/javascript; charset=utf-8"
        )
        handler._send_json.assert_not_called()

    def test_static_asset_path_cannot_escape_the_static_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "static"
            root.mkdir()
            handler = object.__new__(server.StudioHandler)
            handler._send_file = Mock()
            handler._send_json = Mock()
            with patch.object(config, "STATIC_DIR", root):
                handler._send_static_asset("/static/../../outside.js")

        handler._send_file.assert_not_called()
        handler._send_json.assert_called_once_with(404, {"error": "Not found."})


if __name__ == "__main__":
    unittest.main()
