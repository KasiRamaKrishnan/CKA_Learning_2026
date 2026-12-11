import kopf
from kubernetes import client, config
from kubernetes.client.rest import ApiException


GROUP = "learning.example.com"
VERSION = "v1"
PLURAL = "workloadschedules"
MANAGED_BY = "workload-schedule-operator"


def build_cronjob(name, namespace, uid, schedule, message):
    cronjob_name = f"{name[:58]}-task"
    owner = client.V1OwnerReference(
        api_version=f"{GROUP}/{VERSION}",
        kind="WorkloadSchedule",
        name=name,
        uid=uid,
        controller=True,
        block_owner_deletion=True,
    )
    return client.V1CronJob(
        metadata=client.V1ObjectMeta(
            name=cronjob_name,
            namespace=namespace,
            labels={"app.kubernetes.io/managed-by": MANAGED_BY},
            owner_references=[owner],
        ),
        spec=client.V1CronJobSpec(
            schedule=schedule,
            concurrency_policy="Forbid",
            successful_jobs_history_limit=1,
            failed_jobs_history_limit=1,
            job_template=client.V1JobTemplateSpec(
                spec=client.V1JobSpec(
                    template=client.V1PodTemplateSpec(
                        spec=client.V1PodSpec(
                            restart_policy="Never",
                            containers=[
                                client.V1Container(
                                    name="task",
                                    image="busybox:1.36.1",
                                    command=["sh", "-c"],
                                    args=["printf '%s\\n' \"$MESSAGE\"; date"],
                                    env=[
                                        client.V1EnvVar(
                                            name="MESSAGE",
                                            value=message,
                                        )
                                    ],
                                )
                            ],
                        )
                    )
                )
            ),
        ),
    )


def cronjob_matches(existing, desired):
    if existing.spec.schedule != desired.spec.schedule:
        return False
    if existing.spec.concurrency_policy != desired.spec.concurrency_policy:
        return False
    if (
        existing.spec.successful_jobs_history_limit
        != desired.spec.successful_jobs_history_limit
    ):
        return False
    if (
        existing.spec.failed_jobs_history_limit
        != desired.spec.failed_jobs_history_limit
    ):
        return False

    existing_pod = existing.spec.job_template.spec.template.spec
    desired_pod = desired.spec.job_template.spec.template.spec
    if existing_pod.restart_policy != desired_pod.restart_policy:
        return False

    existing_containers = {item.name: item for item in existing_pod.containers}
    api_client = client.ApiClient()
    for wanted in desired_pod.containers:
        current = existing_containers.get(wanted.name)
        if current is None:
            return False
        if (
            current.image != wanted.image
            or current.command != wanted.command
            or current.args != wanted.args
            or api_client.sanitize_for_serialization(current.env)
            != api_client.sanitize_for_serialization(wanted.env)
        ):
            return False

    desired_uid = desired.metadata.owner_references[0].uid
    return any(
        reference.uid == desired_uid and reference.controller
        for reference in (existing.metadata.owner_references or [])
    )


def reconcile(name, namespace, uid, spec):
    desired = build_cronjob(
        name=name,
        namespace=namespace,
        uid=uid,
        schedule=spec["schedule"],
        message=spec["message"],
    )
    api = client.BatchV1Api()
    try:
        existing = api.read_namespaced_cron_job(
            name=desired.metadata.name,
            namespace=namespace,
        )
    except ApiException as error:
        if error.status != 404:
            raise
        api.create_namespaced_cron_job(namespace=namespace, body=desired)
        return f"Created CronJob {desired.metadata.name}"

    if not cronjob_matches(existing, desired):
        api.patch_namespaced_cron_job(
            name=desired.metadata.name,
            namespace=namespace,
            body=desired,
        )
        return f"Reconciled CronJob {desired.metadata.name}"
    return f"CronJob {desired.metadata.name} is up to date"


@kopf.on.startup()
def configure(settings: kopf.OperatorSettings, **_):
    settings.persistence.progress_storage = kopf.AnnotationsProgressStorage()
    settings.persistence.finalizer = "learning.example.com/cleanup"
    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()


@kopf.on.create(GROUP, VERSION, PLURAL)
@kopf.on.update(GROUP, VERSION, PLURAL)
@kopf.on.resume(GROUP, VERSION, PLURAL)
def handle_workload_schedule(spec, name, namespace, uid, **_):
    return reconcile(name, namespace, uid, spec)


@kopf.timer(GROUP, VERSION, PLURAL, interval=30.0)
def keep_cronjob_in_sync(spec, name, namespace, uid, **_):
    return reconcile(name, namespace, uid, spec)
