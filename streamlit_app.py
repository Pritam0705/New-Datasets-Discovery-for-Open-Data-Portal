import streamlit as st
from snowflake.snowpark.context import get_active_session
from snowflake.snowpark.functions import col
import altair as alt
import pandas as pd

session = get_active_session()

st.title("Open data portal - Dataset discovery")
st.caption("Explore dataset clusters discovered from open data portals across cities and counties")

@st.cache_data
def load_category_summary(_session):
    return _session.sql("""
        SELECT
            a.UMBRELLA_CATEGORY,
            a.ASSET_COUNT,
            a.NUM_CLUSTERS,
            COALESCE(c.NUM_CONCEPTS, 0) AS NUM_CONCEPTS
        FROM (
            SELECT UMBRELLA_CATEGORY,
                   COUNT(*) AS ASSET_COUNT,
                   COUNT(DISTINCT CASE WHEN CLUSTER_ID >= 0 THEN CLUSTER_ID END) AS NUM_CLUSTERS
            FROM CATALOG.ASSETS_DISCOVERY.ASSET_CLUSTERS
            GROUP BY UMBRELLA_CATEGORY
        ) a
        LEFT JOIN (
            SELECT UMBRELLA_CATEGORY, COUNT(*) AS NUM_CONCEPTS
            FROM CATALOG.ASSETS_DISCOVERY.CLUSTER_UNIQUE_CONCEPTS
            GROUP BY UMBRELLA_CATEGORY
        ) c ON a.UMBRELLA_CATEGORY = c.UMBRELLA_CATEGORY
        ORDER BY a.ASSET_COUNT DESC
    """).to_pandas()

@st.cache_data
def load_cluster_summary(_session, category):
    df = (
        _session.table("CATALOG.ASSETS_DISCOVERY.ASSET_CLUSTERS")
        .filter((col("UMBRELLA_CATEGORY") == category) & (col("CLUSTER_ID") >= 0))
        .group_by("CLUSTER_ID")
        .agg(col("*").count().alias("CLUSTER_SIZE"))
        .to_pandas()
    )

    concepts_df = (
        _session.table("CATALOG.ASSETS_DISCOVERY.CLUSTER_UNIQUE_CONCEPTS")
        .filter(col("UMBRELLA_CATEGORY") == category)
        .group_by("CLUSTER_ID")
        .agg(col("*").count().alias("NUM_CONCEPTS"))
        .to_pandas()
    )

    if len(df) > 0 and len(concepts_df) > 0:
        df = df.merge(concepts_df, on="CLUSTER_ID", how="left")
        df["NUM_CONCEPTS"] = df["NUM_CONCEPTS"].fillna(0).astype(int)
    elif len(df) > 0:
        df["NUM_CONCEPTS"] = 0

    return df.sort_values("CLUSTER_SIZE", ascending=False).reset_index(drop=True)

@st.cache_data
def load_concepts(_session, category, cluster_id):
    return (
        _session.table("CATALOG.ASSETS_DISCOVERY.CLUSTER_UNIQUE_CONCEPTS")
        .filter((col("UMBRELLA_CATEGORY") == category) & (col("CLUSTER_ID") == cluster_id))
        .select("CONCEPT_NAME", "CONCEPT_DESCRIPTION")
        .to_pandas()
    )

@st.cache_data
def load_assets(_session, category, cluster_id):
    return (
        _session.table("CATALOG.ASSETS_DISCOVERY.ASSET_CLUSTERS")
        .filter((col("UMBRELLA_CATEGORY") == category) & (col("CLUSTER_ID") == cluster_id))
        .select("NAME", "CLEANED_DESCRIPTION", "ATTRIBUTION", "LINK")
        .to_pandas()
    )

summary = load_category_summary(session)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Total assets", f"{summary['ASSET_COUNT'].sum():,}")
c2.metric("Categories", len(summary))
c3.metric("Clusters", f"{summary['NUM_CLUSTERS'].sum():,}")
c4.metric("Unique concepts", f"{summary['NUM_CONCEPTS'].sum():,}")

chart = alt.Chart(summary).mark_bar().encode(
    y=alt.Y("UMBRELLA_CATEGORY:N", sort="-x", title=None),
    x=alt.X("ASSET_COUNT:Q", title="Assets"),
    color=alt.Color("NUM_CLUSTERS:Q", title="Clusters", scale=alt.Scale(scheme="blues")),
    tooltip=["UMBRELLA_CATEGORY", "ASSET_COUNT", "NUM_CLUSTERS", "NUM_CONCEPTS"]
).properties(height=400)

st.altair_chart(chart, use_container_width=True)

st.divider()

selected_category = st.selectbox("Select a category to explore", summary["UMBRELLA_CATEGORY"].tolist())

if selected_category:
    cat_row = summary[summary["UMBRELLA_CATEGORY"] == selected_category].iloc[0]

    c1, c2, c3 = st.columns(3)
    c1.metric("Assets", f"{int(cat_row['ASSET_COUNT']):,}")
    c2.metric("Clusters", int(cat_row["NUM_CLUSTERS"]))
    c3.metric("Concepts", int(cat_row["NUM_CONCEPTS"]))

    clusters = load_cluster_summary(session, selected_category)

    if len(clusters) > 0:
        cluster_labels = {
            int(row["CLUSTER_ID"]): f"Cluster {int(row['CLUSTER_ID'])}  —  {int(row['CLUSTER_SIZE'])} assets, {int(row['NUM_CONCEPTS'])} concepts"
            for _, row in clusters.iterrows()
        }

        selected_cluster = st.selectbox(
            "Select a cluster",
            options=list(cluster_labels.keys()),
            format_func=lambda x: cluster_labels[x],
        )

        if selected_cluster is not None:
            tab_concepts, tab_datasets = st.tabs(["Concepts", "Datasets"])

            with tab_concepts:
                concepts = load_concepts(session, selected_category, int(selected_cluster))
                if len(concepts) > 0:
                    st.dataframe(
                        concepts,
                        column_config={
                            "CONCEPT_NAME": st.column_config.TextColumn("Concept name", width="medium"),
                            "CONCEPT_DESCRIPTION": st.column_config.TextColumn("Description", width="large"),
                        },
                        hide_index=True,
                        use_container_width=True,
                    )
                else:
                    st.caption("No concepts found for this cluster")

            with tab_datasets:
                assets = load_assets(session, selected_category, int(selected_cluster))
                if len(assets) > 0:
                    st.dataframe(
                        assets,
                        column_config={
                            "NAME": st.column_config.TextColumn("Dataset name", width="medium"),
                            "CLEANED_DESCRIPTION": st.column_config.TextColumn("Description", width="large"),
                            "ATTRIBUTION": st.column_config.TextColumn("Source"),
                            "LINK": st.column_config.LinkColumn("Link"),
                        },
                        hide_index=True,
                        use_container_width=True,
                    )
                else:
                    st.caption("No datasets found for this cluster")
    else:
        st.caption("No clusters found for this category")
