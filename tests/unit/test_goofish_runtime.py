from src.services.goofish_runtime import (
    build_search_payload_diagnostics,
    classify_search_payload,
    extract_search_rows_from_payload,
)


RISK_PAYLOAD = {
    'ret': ['RGV587_ERROR::SM::哎哟喂,被挤爆啦,请稍后重试!'],
    'data': {
        'url': 'https://passport.goofish.com/mini_login.htm',
    },
}


LOGIN_PAYLOAD = {
    'ret': ['SUCCESS::调用成功'],
    'data': {
        'url': 'https://passport.goofish.com/mini_login.htm',
    },
}


INVALID_PAYLOAD = {
    'ret': ['SUCCESS::调用成功'],
    'data': {},
}


EMPTY_LAST_PAGE_PAYLOAD = {
    'ret': ['SUCCESS::调用成功'],
    'data': {
        'resultList': [],
        'resultInfo': {
            'searchResControlFields': {'nextPage': 0},
        },
    },
}


NORMAL_PAYLOAD = {
    'ret': ['SUCCESS::调用成功'],
    'data': {
        'resultList': [
            {
                'data': {
                    'item': {
                        'main': {
                            'exContent': {
                                'title': '影视软件合集',
                                'price': [{'text': '¥'}, {'text': '9.9'}],
                                'area': '上海',
                                'userNickName': 'seller',
                                'picUrl': 'https://img.example/1.jpg',
                                'itemId': '123',
                                'oriPrice': '19.9',
                                'fishTags': {'r1': {'tagList': []}},
                            },
                            'clickParam': {'args': {'wantNum': 12, 'publishTime': '1710000000000'}},
                            'targetUrl': 'fleamarket://item?id=123',
                        }
                    }
                }
            }
        ],
        'resultInfo': {
            'hasNextPage': True,
            'searchResControlFields': {'nextPage': 2},
        },
    },
}


def test_classify_search_payload_detects_risk_control():
    result = classify_search_payload(RISK_PAYLOAD)

    assert result.state == 'risk_control'
    assert result.reason == 'search_risk_block'
    assert 'RGV587_ERROR::SM' in (result.detail or '')



def test_classify_search_payload_detects_login_redirect():
    result = classify_search_payload(LOGIN_PAYLOAD)

    assert result.state == 'login_redirect'
    assert result.reason == 'search_login_redirect'
    assert 'mini_login' in (result.detail or '')



def test_classify_search_payload_detects_invalid_payload():
    result = classify_search_payload(INVALID_PAYLOAD)

    assert result.state == 'invalid_payload'
    assert result.reason == 'search_invalid_payload'
    assert 'missing resultList' in (result.detail or '')



def test_classify_search_payload_marks_empty_page_without_next_as_last_page():
    result = classify_search_payload(EMPTY_LAST_PAGE_PAYLOAD)

    assert result.state == 'ok'
    assert result.has_next_page is False
    assert result.items == []



def test_classify_search_payload_and_extract_rows_for_normal_payload():
    result = classify_search_payload(NORMAL_PAYLOAD)
    rows = extract_search_rows_from_payload(NORMAL_PAYLOAD)

    assert result.state == 'ok'
    assert result.has_next_page is True
    assert len(rows) == 1
    assert rows[0]['商品标题'] == '影视软件合集'
    assert rows[0]['商品链接'] == 'https://www.goofish.com/item?id=123'



def test_build_search_payload_diagnostics_exposes_key_fields():
    classification = classify_search_payload(INVALID_PAYLOAD)

    diagnostics = build_search_payload_diagnostics(
        response_url='https://example.com/search',
        payload=INVALID_PAYLOAD,
        classification=classification,
    )

    assert 'state=invalid_payload' in diagnostics
    assert 'response_url=https://example.com/search' in diagnostics
    assert 'redirect_url=-' in diagnostics
    assert 'has_next_page=unknown' in diagnostics
