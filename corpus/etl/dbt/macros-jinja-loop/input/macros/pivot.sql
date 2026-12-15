{% macro amount_by_status(statuses) %}
    {%- for s in statuses %}
    sum(case when status = '{{ s }}' then amount else 0 end) as {{ s }}_amount{{ "," if not loop.last }}
    {%- endfor %}
{% endmacro %}
