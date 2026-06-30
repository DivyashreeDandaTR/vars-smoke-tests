from __future__ import annotations

import io
import json
from typing import Any

import boto3


class AWSClient:
    def __init__(self, region: str = "us-east-1"):
        self.region = region
        self._s3 = boto3.client("s3", region_name=region)
        self._lambda = boto3.client("lambda", region_name=region)
        self._sagemaker = boto3.client("sagemaker", region_name=region)
        self._iam = boto3.client("iam", region_name=region)
        self._ecr = boto3.client("ecr", region_name=region)
        self._ec2 = boto3.client("ec2", region_name=region)
        self._secretsmanager = boto3.client("secretsmanager", region_name=region)
        self._sfn = boto3.client("stepfunctions", region_name=region)

    def s3_head_object(self, bucket: str, key: str) -> dict:
        return self._s3.head_object(Bucket=bucket, Key=key)

    def s3_list_objects(self, bucket: str, prefix: str, max_keys: int = 10) -> list[dict]:
        resp = self._s3.list_objects_v2(Bucket=bucket, Prefix=prefix, MaxKeys=max_keys)
        return resp.get("Contents", [])

    def s3_get_object_bytes(self, bucket: str, key: str) -> bytes:
        resp = self._s3.get_object(Bucket=bucket, Key=key)
        return resp["Body"].read()

    def s3_get_object_json(self, bucket: str, key: str) -> Any:
        return json.loads(self.s3_get_object_bytes(bucket, key))

    def s3_read_parquet_schema(self, bucket: str, key: str) -> list[str]:
        """Return column names from a Parquet file using footer-only byte-range reads (no full download)."""
        import struct
        import pyarrow.parquet as pq

        # Get file size
        head = self._s3.head_object(Bucket=bucket, Key=key)
        file_size = head["ContentLength"]

        # Read last 8 bytes: [4-byte footer_len LE][4-byte magic "PAR1"]
        tail_resp = self._s3.get_object(Bucket=bucket, Key=key, Range=f"bytes={file_size - 8}-{file_size - 1}")
        tail_bytes = tail_resp["Body"].read()
        footer_len = struct.unpack("<I", tail_bytes[:4])[0]

        # Download only the footer thrift bytes
        footer_start = file_size - 8 - footer_len
        footer_resp = self._s3.get_object(Bucket=bucket, Key=key, Range=f"bytes={footer_start}-{file_size - 9}")
        footer_bytes = footer_resp["Body"].read()

        # Build a minimal parseable Parquet buffer:
        #   [4-byte magic][footer_bytes][4-byte footer_len LE][4-byte magic]
        # PyArrow only needs this to read the schema from FileMetaData in the footer.
        magic = b"PAR1"
        buf = magic + footer_bytes + struct.pack("<I", footer_len) + magic
        pf = pq.ParquetFile(io.BytesIO(buf))
        return pf.schema_arrow.names

    def lambda_get_function(self, function_name: str) -> dict:
        return self._lambda.get_function(FunctionName=function_name)

    def lambda_invoke(self, function_name: str, payload: dict) -> dict:
        resp = self._lambda.invoke(FunctionName=function_name, Payload=json.dumps(payload))
        return json.loads(resp["Payload"].read())

    def sagemaker_describe_model(self, model_name: str) -> dict:
        return self._sagemaker.describe_model(ModelName=model_name)

    def ecr_describe_images(self, repository: str, image_tag: str, registry_id: str | None = None) -> dict:
        kwargs: dict[str, Any] = {
            "repositoryName": repository,
            "imageIds": [{"imageTag": image_tag}],
        }
        if registry_id:
            kwargs["registryId"] = registry_id
        return self._ecr.describe_images(**kwargs)

    def iam_get_role(self, role_name: str) -> dict:
        return self._iam.get_role(RoleName=role_name)

    def iam_simulate_principal_policy(
        self,
        policy_source_arn: str,
        action_names: list[str],
        resource_arns: list[str] | None = None,
    ) -> dict:
        return self._iam.simulate_principal_policy(
            PolicySourceArn=policy_source_arn,
            ActionNames=action_names,
            ResourceArns=resource_arns or ["*"],
        )

    def ec2_describe_subnets(self, subnet_ids: list[str]) -> list[dict]:
        resp = self._ec2.describe_subnets(SubnetIds=subnet_ids)
        return resp["Subnets"]

    def get_secret(self, secret_name: str) -> dict:
        resp = self._secretsmanager.get_secret_value(SecretId=secret_name)
        return json.loads(resp["SecretString"])

    def sfn_describe_state_machine(self, state_machine_arn: str) -> dict:
        return self._sfn.describe_state_machine(stateMachineArn=state_machine_arn)

    def ec2_describe_instance_type_offerings(
        self,
        instance_types: list[str],
        location_type: str = "availability-zone",
    ) -> list[dict]:
        resp = self._ec2.describe_instance_type_offerings(
            LocationType=location_type,
            Filters=[{"Name": "instance-type", "Values": instance_types}],
        )
        return resp.get("InstanceTypeOfferings", [])

    def service_quotas_get(self, service_code: str, quota_code: str) -> dict:
        client = boto3.client("service-quotas", region_name=self.region)
        return client.get_service_quota(ServiceCode=service_code, QuotaCode=quota_code)

    def s3_get_bucket_lifecycle(self, bucket: str) -> list[dict]:
        resp = self._s3.get_bucket_lifecycle_configuration(Bucket=bucket)
        return resp.get("Rules", [])
