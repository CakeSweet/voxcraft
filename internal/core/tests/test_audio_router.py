import subprocess
import unittest
from unittest.mock import Mock, call, patch

from internal.core.src import audio_router
from internal.core.src.audio_router import AudioDeviceItem, AudioRouter


class VirtualOutputDetectionTests(unittest.TestCase):
    def test_recognizes_cable_and_virtual_output_names(self):
        self.assertTrue(audio_router._is_virtual_output_name(
            "CABLE Input (VB-Audio Virtual Cable)"
        ))
        self.assertTrue(audio_router._is_virtual_output_name("Generic Virtual Output"))

    def test_does_not_classify_physical_speakers_as_virtual(self):
        self.assertFalse(audio_router._is_virtual_output_name(
            "Speakers (Realtek(R) Audio)"
        ))

    def test_linux_virtual_microphone_uses_only_cable_input(self):
        with (
            patch.object(audio_router.sys, "platform", "linux"),
            patch.object(
                audio_router.sd,
                "query_devices",
                return_value={
                    "name": "Other_Virtual_Output",
                    "max_output_channels": 2,
                },
            ),
        ):
            self.assertFalse(AudioRouter.is_virtual_output(4))

        with (
            patch.object(audio_router.sys, "platform", "linux"),
            patch.object(
                audio_router.sd,
                "query_devices",
                return_value={
                    "name": "CABLE Input",
                    "max_output_channels": 2,
                },
            ),
        ):
            self.assertTrue(AudioRouter.is_virtual_output(4))

    def test_start_rejects_physical_output_before_opening_audio(self):
        router = AudioRouter(Mock())
        with patch.object(AudioRouter, "is_virtual_output", return_value=False):
            started, message = router.start(in_idx=0, out_idx=1)

        self.assertFalse(started)
        self.assertIn("saída virtual", message)
        self.assertFalse(router.running)


class LinuxVirtualOutputSetupTests(unittest.TestCase):
    def setUp(self):
        self.router = AudioRouter(Mock())

    def test_non_linux_platform_does_not_attempt_to_configure_sink(self):
        with patch.object(audio_router.sys, "platform", "win32"):
            result = self.router.ensure_linux_virtual_output()

        self.assertEqual(
            result,
            {
                "supported": False,
                "available": False,
                "microphoneAvailable": None,
                "created": False,
                "canRetry": False,
                "message": None,
            },
        )

    def test_reuses_existing_output_and_creates_named_microphone_source(self):
        virtual_output = AudioDeviceItem(
            4, "CABLE Input", "PulseAudio", 0, 2, 48000
        )
        source_lists = iter([
            [{"name": "cable_input.monitor"}],
            [
                {"name": "cable_input.monitor"},
                {"name": "cable_output", "description": "CABLE Output"},
            ],
        ])
        load_result = subprocess.CompletedProcess(
            args=["pactl", "load-module"],
            returncode=0,
            stdout="43\n",
            stderr="",
        )
        with (
            patch.object(audio_router.sys, "platform", "linux"),
            patch.object(
                AudioRouter, "refresh_backend", return_value=([], [virtual_output])
            ),
            patch.object(
                audio_router,
                "_linux_sound_endpoints",
                side_effect=lambda kind: (
                    [{
                        "name": "cable_input",
                        "description": "CABLE Input",
                    }]
                    if kind == "sinks"
                    else next(source_lists)
                ),
            ),
            patch.object(
                audio_router, "_run_pactl", return_value=load_result
            ) as run_pactl,
        ):
            result = self.router.ensure_linux_virtual_output()

        self.assertTrue(result["available"])
        self.assertTrue(result["microphoneAvailable"])
        self.assertFalse(result["created"])
        self.assertTrue(result["microphoneCreated"])
        self.assertIsNone(self.router._virtual_output_module_id)
        self.assertEqual(self.router._virtual_microphone_module_id, "43")
        run_pactl.assert_called_once_with(
            [
                "load-module",
                "module-remap-source",
                "source_name=cable_output",
                "master=cable_input.monitor",
                '''source_properties="device.description='CABLE Output'"''',
            ],
            timeout=5,
        )

    def test_creates_named_sink_and_microphone_and_refreshes_devices(self):
        virtual_output = AudioDeviceItem(
            7, "CABLE Input", "PulseAudio", 0, 2, 48000
        )
        sink_load_result = subprocess.CompletedProcess(
            args=["pactl", "load-module"],
            returncode=0,
            stdout="42\n",
            stderr="",
        )
        microphone_load_result = subprocess.CompletedProcess(
            args=["pactl", "load-module"],
            returncode=0,
            stdout="43\n",
            stderr="",
        )
        source_lists = iter([
            [{"name": "cable_input.monitor"}],
            [
                {"name": "cable_input.monitor"},
                {"name": "cable_output", "description": "CABLE Output"},
            ],
        ])
        with (
            patch.object(audio_router.sys, "platform", "linux"),
            patch.object(
                AudioRouter,
                "refresh_backend",
                side_effect=[([], []), ([], [virtual_output])],
            ),
            patch.object(
                audio_router,
                "_linux_sound_endpoints",
                side_effect=lambda kind: (
                    []
                    if kind == "sinks" and self.router._virtual_output_module_id is None
                    else [{
                        "name": "cable_input",
                        "description": "CABLE Input",
                    }]
                    if kind == "sinks"
                    else next(source_lists)
                ),
            ),
            patch.object(
                audio_router,
                "_run_pactl",
                side_effect=[sink_load_result, microphone_load_result],
            ) as run_pactl,
        ):
            result = self.router.ensure_linux_virtual_output()

        self.assertTrue(result["supported"])
        self.assertTrue(result["available"])
        self.assertTrue(result["microphoneAvailable"])
        self.assertTrue(result["created"])
        self.assertTrue(result["microphoneCreated"])
        self.assertFalse(result["canRetry"])
        self.assertEqual(self.router._virtual_output_module_id, "42")
        self.assertEqual(self.router._virtual_microphone_module_id, "43")
        self.assertEqual(run_pactl.call_args_list, [
            call(
                [
                    "load-module",
                    "module-null-sink",
                    "sink_name=cable_input",
                    '''sink_properties="device.description='CABLE Input'"''',
                ],
                timeout=5,
            ),
            call(
                [
                    "load-module",
                    "module-remap-source",
                    "source_name=cable_output",
                    "master=cable_input.monitor",
                    '''source_properties="device.description='CABLE Output'"''',
                ],
                timeout=5,
            ),
        ])

    def test_creates_own_route_instead_of_using_another_virtual_output(self):
        external_output = AudioDeviceItem(
            5, "Other_Virtual_Output", "PulseAudio", 0, 2, 48000
        )
        cable_input = AudioDeviceItem(
            7, "CABLE Input", "PulseAudio", 0, 2, 48000
        )
        sink_load_result = subprocess.CompletedProcess(
            args=["pactl", "load-module"],
            returncode=0,
            stdout="42\n",
            stderr="",
        )
        microphone_load_result = subprocess.CompletedProcess(
            args=["pactl", "load-module"],
            returncode=0,
            stdout="43\n",
            stderr="",
        )
        source_lists = iter([
            [{"name": "cable_input.monitor"}],
            [
                {"name": "cable_input.monitor"},
                {"name": "cable_output", "description": "CABLE Output"},
            ],
        ])

        def list_server_endpoints(kind):
            if kind == "sources":
                return next(source_lists)
            if self.router._virtual_output_module_id is None:
                return [{
                    "name": "other_virtual_output",
                    "description": "Other_Virtual_Output",
                }]
            return [
                {
                    "name": "other_virtual_output",
                    "description": "Other_Virtual_Output",
                },
                {
                    "name": "cable_input",
                    "description": "CABLE Input",
                },
            ]

        with (
            patch.object(audio_router.sys, "platform", "linux"),
            patch.object(
                AudioRouter,
                "refresh_backend",
                side_effect=[
                    ([], [external_output]),
                    ([], [external_output, cable_input]),
                ],
            ),
            patch.object(
                audio_router,
                "_linux_sound_endpoints",
                side_effect=list_server_endpoints,
            ),
            patch.object(
                audio_router,
                "_run_pactl",
                side_effect=[sink_load_result, microphone_load_result],
            ) as run_pactl,
        ):
            result = self.router.ensure_linux_virtual_output()

        self.assertTrue(result["available"])
        self.assertTrue(result["microphoneAvailable"])
        self.assertTrue(result["created"])
        self.assertTrue(result["microphoneCreated"])
        self.assertEqual(
            run_pactl.call_args_list[1],
            call(
                [
                    "load-module",
                    "module-remap-source",
                    "source_name=cable_output",
                    "master=cable_input.monitor",
                    '''source_properties="device.description='CABLE Output'"''',
                ],
                timeout=5,
            ),
        )

    def test_does_not_create_duplicate_when_server_sink_is_not_exposed(self):
        with (
            patch.object(audio_router.sys, "platform", "linux"),
            patch.object(AudioRouter, "refresh_backend", return_value=([], [])),
            patch.object(
                audio_router,
                "_linux_sound_endpoints",
                return_value=[
                    {
                        "name": "custom_sink",
                        "description": "CABLE Input",
                    }
                ],
            ),
            patch.object(audio_router, "_run_pactl") as run_pactl,
        ):
            result = self.router.ensure_linux_virtual_output()

        self.assertFalse(result["available"])
        self.assertFalse(result["microphoneAvailable"])
        self.assertFalse(result["created"])
        self.assertFalse(result["canRetry"])
        self.assertIn("PortAudio", result["message"])
        run_pactl.assert_not_called()

    def test_does_not_expose_own_virtual_microphone_as_input(self):
        microphone = AudioDeviceItem(
            2, "CABLE Output", "PulseAudio", 1, 0, 48000
        )
        physical = AudioDeviceItem(
            3, "USB Microphone", "PulseAudio", 1, 0, 48000
        )
        with (
            patch.object(audio_router.sys, "platform", "linux"),
            patch.object(
                audio_router,
                "_linux_sound_endpoints",
                return_value=[
                    {"name": "cable_output", "description": "CABLE Output"},
                    {"name": "usb_microphone", "description": "USB Microphone"},
                ],
            ),
        ):
            visible = audio_router._desktop_devices(
                [microphone, physical], is_input=True
            )

        self.assertEqual(visible, [physical])

    def test_releases_only_modules_owned_by_the_router(self):
        self.router._virtual_output_module_id = "42"
        self.router._virtual_microphone_module_id = "43"
        with patch.object(audio_router, "_run_pactl") as run_pactl:
            self.router.release_linux_virtual_output()

        self.assertEqual(
            run_pactl.call_args_list,
            [
                call(["unload-module", "43"]),
                call(["unload-module", "42"]),
            ],
        )
        self.assertIsNone(self.router._virtual_output_module_id)
        self.assertIsNone(self.router._virtual_microphone_module_id)


class MonitorEchoReferenceTests(unittest.TestCase):
    def test_push_monitor_audio_never_feeds_processed_voice_to_echo_reference(self):
        dsp = Mock()
        dsp.last_soundpad_chunk = None
        router = AudioRouter(dsp)
        router.active_mon_sr = 48000
        router.monitor_enabled = True
        router.soundpad_monitor_enabled = False
        router._ref_stream = None
        router._mon_stream = Mock()

        voice = [0.25] * 256
        with patch.object(audio_router, "_resample_linear", side_effect=lambda x, *_a: x):
            router._push_monitor_audio(voice, 48000)

        dsp.push_echo_reference.assert_not_called()

        soundpad_chunk = [0.1] * 256
        dsp.last_soundpad_chunk = soundpad_chunk
        with patch.object(audio_router, "_resample_linear", side_effect=lambda x, *_a: x):
            router._push_monitor_audio(voice, 48000)

        dsp.push_echo_reference.assert_called_once_with(soundpad_chunk, sample_rate=48000)

    def test_loopback_reference_pauses_while_voice_monitor_is_enabled(self):
        dsp = Mock()
        router = AudioRouter(dsp)
        router.running = True
        router.monitor_enabled = True

        captured_callbacks = []

        class FakeInputStream:
            def __init__(self, **kwargs):
                captured_callbacks.append(kwargs["callback"])

            def start(self):
                pass

            def stop(self):
                pass

            def close(self):
                pass

        fake_devices = [
            {"name": "USB Mic", "max_input_channels": 1, "max_output_channels": 0, "default_samplerate": 48000},
            {"name": "VoxCraft Virtual Output", "max_input_channels": 0, "max_output_channels": 2, "default_samplerate": 48000},
            {"name": "Built-in Audio Analog Stereo.monitor", "max_input_channels": 2, "max_output_channels": 0, "default_samplerate": 48000},
        ]

        def fake_query_devices(idx=None):
            return fake_devices if idx is None else fake_devices[idx]

        with (
            patch.object(audio_router.sys, "platform", "linux"),
            patch.object(
                audio_router,
                "_run_pactl",
                return_value=Mock(stdout="Built-in Audio Analog Stereo\n"),
            ),
            patch.object(audio_router, "_linux_sound_endpoints", return_value=[]),
            patch.object(audio_router.sd, "query_devices", side_effect=fake_query_devices),
            patch.object(audio_router.sd, "InputStream", side_effect=FakeInputStream),
        ):
            router._start_echo_reference_unlocked(in_idx=0, out_idx=1, target_sr=48000, blocksize=256)

        self.assertEqual(len(captured_callbacks), 1)
        ref_cb = captured_callbacks[0]
        frame = audio_router.np.full((256, 2), 0.3, dtype=audio_router.np.float32)

        # Com "Escutar minha voz" ativo, loopback NÃO pode alimentar push_echo_reference
        ref_cb(frame, 256, None, None)
        dsp.push_echo_reference.assert_not_called()

        # Ao desativar a escuta, o loopback volta a alimentar o AEC normalmente
        router.monitor_enabled = False
        ref_cb(frame, 256, None, None)
        self.assertEqual(dsp.push_echo_reference.call_count, 1)

    def test_toggling_default_monitor_resets_echo_reference(self):
        dsp = Mock()
        router = AudioRouter(dsp)
        router.running = True
        router.active_sr = 48000
        router.active_block = 256
        router.last_used_out_idx = 1
        router._mon_stream = Mock()

        router.set_default_monitor(True)
        self.assertTrue(router.monitor_enabled)
        self.assertEqual(dsp.reset_echo_reference.call_count, 1)

        router.set_default_monitor(False)
        self.assertFalse(router.monitor_enabled)
        self.assertEqual(dsp.reset_echo_reference.call_count, 2)


class FifoAndDeviceMatchingTests(unittest.TestCase):
    def test_sample_fifo_handles_chunk_boundaries_and_overflow_drop(self):
        fifo = audio_router._SampleFifo(max_samples=10)
        # Vazio retorna zeros
        empty = fifo.pop(4)
        self.assertEqual(list(empty), [0.0, 0.0, 0.0, 0.0])

        fifo.push(audio_router.np.array([1, 2, 3], dtype=audio_router.np.float32))
        fifo.push(audio_router.np.array([4, 5, 6, 7], dtype=audio_router.np.float32))
        first = fifo.pop(5)
        self.assertEqual(list(first), [1.0, 2.0, 3.0, 4.0, 5.0])

        # Exceder max_samples descarta blocos antigos mantendo latência limitada
        for val in (10, 20, 30, 40):
            fifo.push(audio_router.np.full(5, val, dtype=audio_router.np.float32))
        remaining = fifo.pop(10)
        self.assertEqual(float(remaining[-1]), 40.0)

        fifo.clear()
        self.assertEqual(list(fifo.pop(3)), [0.0, 0.0, 0.0])

    def test_resample_linear_scales_length_and_preserves_dc(self):
        dc = audio_router.np.full(480, 0.42, dtype=audio_router.np.float32)
        down = audio_router._resample_linear(dc, 48000, 24000)
        self.assertEqual(len(down), 240)
        audio_router.np.testing.assert_allclose(down, 0.42, atol=1e-5)

        same = audio_router._resample_linear(dc, 48000, 48000)
        self.assertIs(same, dc)

        empty = audio_router._resample_linear(audio_router.np.empty(0, dtype=audio_router.np.float32), 48000, 44100)
        self.assertEqual(len(empty), 0)

    def test_name_similarity_matches_mme_truncation_and_usb_prefixes(self):
        self.assertEqual(audio_router._name_similarity("HyperX QuadCast", "HyperX QuadCast"), 100)
        self.assertGreaterEqual(
            audio_router._name_similarity(
                "Microfone (2- HyperX QuadCast S)",
                "Microfone (HyperX QuadCast S)",
            ),
            80,
        )
        self.assertGreaterEqual(
            audio_router._name_similarity(
                "CABLE Input (VB-Audio Virtual Cable)",
                "CABLE Input (VB-Audio Virtual C",
            ),
            80,
        )
        self.assertEqual(
            audio_router._name_similarity("Microfone (Blue Yeti)", "Alto-falantes (Sony WH1000)"),
            0,
        )

    def test_default_monitor_index_handles_missing_default_device_gracefully(self):
        class BrokenDefault:
            @property
            def device(self):
                raise audio_router.sd.PortAudioError("no audio backend")

        with (
            patch.object(audio_router.sys, "platform", "darwin"),
            patch.object(audio_router.sd, "default", BrokenDefault()),
        ):
            self.assertIsNone(AudioRouter._default_monitor_index())


if __name__ == "__main__":
    unittest.main()

