from extensions.discovery.keyword_extractor import DiscoveryKeywordExtractor


def test_keyword_extractor_returns_fixed_count_keywords_from_title_and_description():
    extractor = DiscoveryKeywordExtractor()

    result = extractor.extract(
        title="HashcatGUI 2025 最新版 密码恢复工具",
        description="支持 zip rar 7z 解密，附带跑包字典和详细教程。",
        limit=3,
    )

    assert len(result) == 3
    assert any("HashcatGUI" in keyword or "Hashcat" in keyword for keyword in result)


def test_keyword_extractor_returns_empty_when_context_is_blank():
    extractor = DiscoveryKeywordExtractor()

    assert extractor.extract(title="", description="", limit=3) == []
