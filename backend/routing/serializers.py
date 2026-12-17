from rest_framework import serializers


class AnalyzeRouteRequestSerializer(serializers.Serializer):
    origin = serializers.JSONField(required=True)
    destination = serializers.JSONField(required=True)
    departure_time = serializers.DateTimeField(required=True)
    load_weight_lbs = serializers.FloatField(min_value=0.0, max_value=200000.0)
    sample_interval_miles = serializers.ChoiceField(choices=[10, 25, 50], default=25)
    scenario = serializers.ChoiceField(
        choices=["live", "winter_storm", "high_wind"],
        default="live",
        required=False,
    )

    def validate_origin(self, value):
        if not value:
            raise serializers.ValidationError("Origin is required.")
        return value

    def validate_destination(self, value):
        if not value:
            raise serializers.ValidationError("Destination is required.")
        return value
