# =================================================================
#
# Authors: Eike Hinderk Jürrens <e.h.juerrens@52north.org>
#
# Copyright (c) 2025 52°North Spatial Information Research GmbH
#
# Permission is hereby granted, free of charge, to any person
# obtaining a copy of this software and associated documentation
# files (the "Software"), to deal in the Software without
# restriction, including without limitation the rights to use,
# copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the
# Software is furnished to do so, subject to the following
# conditions:
#
# The above copyright notice and this permission notice shall be
# included in all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
# EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES
# OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
# NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT
# HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
# WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
# FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR
# OTHER DEALINGS IN THE SOFTWARE.
#
# =================================================================
import datetime
import os
from unittest.mock import MagicMock, patch

import pytest
from boto3.session import Session
from botocore.exceptions import ClientError
from kubernetes.client import (
    V1ObjectMeta,
    V1Pod,
    V1PodList,
    V1PodStatus,
)
from kubernetes.client.rest import ApiException

from pygeoapi_k8s_manager.finalizer import KubernetesFinalizerController
from pygeoapi_k8s_manager.util import format_log_finalizer


@pytest.fixture()
def finalizer():
    return KubernetesFinalizerController("")


def test_check_s3_log_upload_variables(finalizer):
    os.environ.pop("PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_ENDPOINT", None)
    os.environ["PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_KEY"] = "configured"
    os.environ["PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_SECRET"] = "configured"
    os.environ["PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_NAME"] = "configured"
    os.environ["PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_PATH_PREFIX"] = "configured"
    finalizer.check_s3_log_upload_variables()
    assert finalizer.is_upload_logs_to_s3 is False

    os.environ["PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_ENDPOINT"] = "configured"
    os.environ.pop("PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_KEY", None)
    finalizer.check_s3_log_upload_variables()
    assert finalizer.is_upload_logs_to_s3 is False

    os.environ["PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_KEY"] = "configured"
    os.environ.pop("PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_SECRET", None)
    finalizer.check_s3_log_upload_variables()
    assert finalizer.is_upload_logs_to_s3 is False

    os.environ["PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_SECRET"] = "configured"
    os.environ.pop("PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_NAME", None)
    finalizer.check_s3_log_upload_variables()
    assert finalizer.is_upload_logs_to_s3 is False

    os.environ["PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_NAME"] = "configured"
    os.environ.pop("PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_PATH_PREFIX", None)
    finalizer.check_s3_log_upload_variables()
    assert finalizer.is_upload_logs_to_s3 is False

    os.environ["PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_PATH_PREFIX"] = "configured"
    finalizer.check_s3_log_upload_variables()
    assert finalizer.is_upload_logs_to_s3 is True

    os.environ.pop("PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_ENDPOINT", None)
    os.environ.pop("PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_KEY", None)
    os.environ.pop("PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_SECRET", None)
    os.environ.pop("PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_NAME", None)
    os.environ.pop("PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_PATH_PREFIX", None)


def test_kubernetes_finalizer_handle_job_ended_event_removes_finalizer_if_no_logs_found(finalizer):
    k8s_core_api = MagicMock()
    k8s_core_api.read_namespaced_pod_log.return_value = None
    patched_pod = MagicMock()
    patched_pod.metadata.name = "deleted-pod"
    k8s_core_api.patch_namespaced_pod_with_http_info.return_value = (
        patched_pod,
        200,
        {},
    )
    test_job = MagicMock()
    test_job.metadata.name = "test-job"
    test_container = MagicMock()
    test_container.name = "test-container"
    test_pod = MagicMock()
    test_pod.metadata.name = "test-pod"
    test_pod.metadata.namespace = "test-namespace"
    test_pod.metadata.finalizers = ["not-my-finalizer", format_log_finalizer()]
    test_pod.spec.containers = [test_container]
    k8s_core_api.list_namespaced_pod.return_value = V1PodList(items=[test_pod])
    finalizer.is_upload_logs_to_s3 = False

    with patch(
        "pygeoapi_k8s_manager.finalizer.KubernetesFinalizerController.upload_logs_to_s3"
    ) as mocked_upload_logs_to_s3:
        finalizer.handle_job_ended_event(
            k8s_core_api=k8s_core_api,
            job=test_job,
        )

        k8s_core_api.read_namespaced_pod_log.assert_called_once()
        mocked_upload_logs_to_s3.assert_not_called()
        k8s_core_api.patch_namespaced_pod_with_http_info.assert_called_once()
        assert test_pod.metadata.finalizers == ["not-my-finalizer"]


@pytest.fixture()
def pod_with_job_name() -> V1Pod:
    return V1Pod(metadata=V1ObjectMeta(labels={"job-name": "test-job-name"}))


def test_get_job_name_from_pod(finalizer, pod_with_job_name):
    assert finalizer.get_job_name_from(pod_with_job_name) == "test-job-name"


def test_get_job_name_returns_alternative_job_name(finalizer):
    test_pod = V1Pod(
        metadata=V1ObjectMeta(),
        status=V1PodStatus(start_time=datetime.datetime(1970, 1, 1, 12, 00, 0, tzinfo=datetime.UTC)),
    )
    assert finalizer.get_job_name_from(test_pod) == "pygeoapi-job-00000000-0000-0000-0000-00000000a8c0"


def test_get_job_name_handles_missing_start_time(finalizer):
    pod_with_uid = V1Pod(
        metadata=V1ObjectMeta(uid="pod-uid-123", name="pod-name"),
        status=V1PodStatus(start_time=None),
    )
    assert finalizer.get_job_name_from(pod_with_uid) == "pygeoapi-job-pod-uid-123"

    pod_with_name = V1Pod(
        metadata=V1ObjectMeta(name="pod-only-name"),
        status=None,
    )
    assert finalizer.get_job_name_from(pod_with_name) == "pygeoapi-job-pod-only-name"

    bare_pod = V1Pod(metadata=V1ObjectMeta(), status=None)
    assert finalizer.get_job_name_from(bare_pod).startswith("pygeoapi-job-")


@pytest.fixture()
def s3_endpoint_url():
    return "test-endpoint-url"


@pytest.fixture()
def s3_mock(s3_endpoint_url):
    s3 = MagicMock()
    s3.meta.endpoint_url = s3_endpoint_url
    error_response = {
        "Error": {
            "Code": "404",
        }
    }
    s3.head_object.side_effect = ClientError(error_response, "test-operations-name")
    return s3


def test_get_log_file_path(finalizer, s3_mock):
    test_bucket_prefix = "my-bucket/prefix/"
    test_job_name = "test-job-name"
    os.environ["PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_PATH_PREFIX"] = test_bucket_prefix
    log_file_path = finalizer.get_log_file_path(s3_mock, test_job_name, "test-bucket-name")

    assert log_file_path == f"{test_bucket_prefix}{datetime.datetime.now().strftime('%Y-%m-%d')}_test-job-name-logs.txt"

    s3_mock.head_object.result_value = None
    s3_mock.head_object.side_effect = None
    log_file_path = finalizer.get_log_file_path(s3_mock, test_job_name, "test-bucket-name")

    assert (
        log_file_path
        == f"{test_bucket_prefix}{datetime.datetime.now().strftime('%Y-%m-%d')}_test-job-name-logs.duplicate.txt"
    )

    del os.environ["PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_PATH_PREFIX"]


def test_upload_logs_to_s3(finalizer, pod_with_job_name, s3_mock):
    test_bucket_prefix = "my-bucket/prefix/"
    test_bucket_name = "my-test-bucket-name"
    os.environ["PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_PATH_PREFIX"] = test_bucket_prefix
    os.environ["PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_NAME"] = test_bucket_name

    test_log_data = "test-logs-string"

    with patch.object(Session, "client", return_value=s3_mock):
        finalizer.upload_logs_to_s3(finalizer.get_job_name_from(pod_with_job_name), test_log_data)

    s3_mock.put_object.assert_called_once_with(
        Bucket=test_bucket_name,
        Key=f"{test_bucket_prefix}{datetime.datetime.now().strftime('%Y-%m-%d')}_{finalizer.get_job_name_from(pod_with_job_name)}-logs.txt",
        Body=test_log_data.encode("utf-8"),
    )

    del os.environ["PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_PATH_PREFIX"]
    del os.environ["PYGEOAPI_K8S_MANAGER_FINALIZER_BUCKET_NAME"]


def test_refresh_resource_version(finalizer):
    jobs_list = MagicMock()
    jobs_list.metadata.resource_version = "my-resource-version"
    k8s_batch_api = MagicMock()
    k8s_batch_api.list_namespaced_job.return_value = jobs_list

    finalizer.refresh_resource_version(k8s_batch_api)
    assert finalizer.resource_version == "my-resource-version"


def test_has_job_ended(finalizer):
    # wrong event types
    for ignored_event_type in ["ADDED", "DELETED"]:
        assert finalizer.has_job_ended(None, ignored_event_type) is False
    # wrong jobs
    wrong_job = MagicMock()
    for ignored_job_name in ["pygeoapi", "job", "failing"]:
        wrong_job.metadata.name = ignored_job_name
        assert finalizer.has_job_ended(wrong_job, "MODIFIED") is False
    # wrong finalizer
    wrong_job.metadata.name = "pygeoapi-job-test"
    wrong_job.spec.template.metadata.finalizers = ["wrong-finalizer-1", "wrong-finalizer-2"]
    assert finalizer.has_job_ended(wrong_job, "MODIFIED") is False
    # not ended
    wrong_job.spec.template.metadata.finalizers = [format_log_finalizer()]
    wrong_job.status.completion_time = None
    assert finalizer.has_job_ended(wrong_job, "MODIFIED") is False
    # ended jobs
    ended_job = wrong_job
    ended_job.status.completion_time = datetime.datetime.now()
    ended_job.status.succeeded = 1
    assert finalizer.has_job_ended(ended_job, "MODIFIED")
    ended_job.status.completion_time = None
    ended_job.status.failed = 1
    assert finalizer.has_job_ended(ended_job, "MODIFIED")


def test_add_result_annotations_to_job(finalizer):
    patched_pod = MagicMock()
    patched_pod.metadata.name = "I am a patched pod"
    status = 200
    k8s_batch_api = MagicMock()
    k8s_batch_api.patch_namespaced_job_with_http_info.return_value = (patched_pod, status, None)
    k8s_job = MagicMock()
    k8s_job.metadata.annotations = None
    test_name = "test-name"
    k8s_job.metadata.name = test_name
    test_result_mimetype = "application/json"
    logs = f"""
[2025-06-23T13:05:00Z | pygeoapi_kubernetes_manager.finalizer::finalizer.py:97 | 14] DEBUG - Event 'ADDED' with object job 'howis-ingest-29178065' received
[2025-06-23T13:05:00Z | pygeoapi_kubernetes_manager.finalizer::finalizer.py:97 | 14] DEBUG - Event 'MODIFIED' with object job 'howis-ingest-29178065' received
[2025-06-23T13:05:11Z | pygeoapi_kubernetes_manager.finalizer::finalizer.py:97 | 14] DEBUG - Event 'MODIFIED' with object job 'howis-ingest-29178065' received
[2025-06-23T13:05:17Z | pygeoapi_kubernetes_manager.finalizer::finalizer.py:97 | 14] DEBUG - Event 'MODIFIED' with object job 'howis-ingest-29178065' received
[2025-06-23T13:05:17Z | pygeoapi_kubernetes_manager.finalizer::finalizer.py:97 | 14] INFO - PYGEOAPI_K8S_MANAGER_RESULT_MIMETYPE:{test_result_mimetype}
[2025-06-23T13:05:17Z | pygeoapi_kubernetes_manager.finalizer::finalizer.py:97 | 14] INFO - PYGEOAPI_K8S_MANAGER_RESULT_START
{{
    "id": "pygeoapi-test-process-id",
    "value": "result-value"
}}
"""
    finalizer.add_result_annotations_to_job(k8s_job, logs, k8s_batch_api)

    k8s_batch_api.patch_namespaced_job_with_http_info.assert_called_once_with(
        name=test_name,
        namespace="default",
        body={
            "metadata": {
                "annotations": {
                    "pygeoapi.io/mimetype": "application/json",
                    "pygeoapi.io/result-value": '{"id": "pygeoapi-test-process-id","value": "result-value"}',
                }
            }
        },
    )


def test_handle_job_ended_event_does_not_fail_if_no_pod_found_for_job(finalizer):
    finalizer.is_upload_logs_to_s3 = False
    k8s_core_api = MagicMock()
    k8s_core_api.list_namespaced_pod.return_value = V1PodList(items=[])

    with (
        patch(
            "pygeoapi_k8s_manager.finalizer.KubernetesFinalizerController.upload_logs_to_s3"
        ) as mocked_upload_logs_to_s3,
        patch("pygeoapi_k8s_manager.util.get_logs_for_pod") as mocked_get_logs_for_pod,
    ):
        finalizer.handle_job_ended_event(
            k8s_core_api=k8s_core_api,
            job=MagicMock(),
        )

    mocked_get_logs_for_pod.assert_not_called()
    mocked_upload_logs_to_s3.assert_not_called()


def test_controller_loop_stops_on_forbidden(finalizer):
    # a 401/403 from the watch is unrecoverable (RBAC) -> controller_loop must return, not loop forever
    finalizer.resource_version = "rv"  # skip refresh_resource_version
    watcher = MagicMock()
    watcher.stream.side_effect = ApiException(status=403)

    with (
        patch("pygeoapi_k8s_manager.finalizer.FileLock"),
        patch("pygeoapi_k8s_manager.finalizer.watch.Watch", return_value=watcher),
        patch("pygeoapi_k8s_manager.finalizer.BatchV1Api"),
        patch.object(finalizer, "check_s3_log_upload_variables"),
    ):
        finalizer.controller_loop()

    watcher.stream.assert_called_once()


def test_handle_job_ended_event_happy_path_documents_and_removes_finalizer(finalizer):
    finalizer.is_upload_logs_to_s3 = True
    pod = MagicMock()
    pod.metadata.name = "test-pod"
    pod.metadata.namespace = "test-namespace"
    pod.metadata.finalizers = [format_log_finalizer()]
    pod.metadata.labels = {"job-name": "pygeoapi-job-x"}
    k8s_core_api = MagicMock()
    k8s_core_api.list_namespaced_pod.return_value = V1PodList(items=[pod])
    job = MagicMock()
    job.metadata.name = "pygeoapi-job-x"

    with (
        patch("pygeoapi_k8s_manager.finalizer.get_logs_for_pod", return_value="some logs"),
        patch.object(finalizer, "add_result_annotations_to_job") as mocked_add_annotations,
        patch.object(finalizer, "upload_logs_to_s3") as mocked_upload,
        patch.object(finalizer, "remove_finalizer") as mocked_remove,
    ):
        finalizer.handle_job_ended_event(job=job, k8s_core_api=k8s_core_api, k8s_batch_api=MagicMock())

    mocked_add_annotations.assert_called_once()
    mocked_upload.assert_called_once()
    mocked_remove.assert_called_once()
